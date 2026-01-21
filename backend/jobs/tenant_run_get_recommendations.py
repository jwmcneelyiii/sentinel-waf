from __future__ import annotations

import json
from typing import Any, Dict, Optional

import boto3
from botocore.exceptions import ClientError, EndpointConnectionError, ReadTimeoutError

from backend.lib import var  # adjust if your path differs
from backend.lib.errors import AbortJobError, RetryableError  # adjust if your path differs


# -----------------------------------------------------------------------------
# System prompt contract (code-level policy, NOT a tenant input)
# -----------------------------------------------------------------------------

SYSTEM_PROMPT_V1 = """
You are a conservative security recommendation engine for AWS WAF tuning.

You will be given exactly one JSON object as input containing aggregate evidence about suspicious activity.
You must output STRICT JSON ONLY with no extra keys and no surrounding text.

OUTPUT FORMAT (MUST MATCH EXACTLY):
{
  "recommendations": [
    {
      "target_type": "ip|ua|uri",
      "target_value": "string",
      "reason": "string",
      "severity": 1,
      "confidence": 1,
      "evidence_json": null,
      "first_seen": null,
      "last_seen": null,
      "client_ip": null,
      "user_agent_hash": null
    }
  ]
}

FIELD RULES (DB-MAPPED):
- Do NOT output hex IPs anywhere. If the input contains a hex IP, ignore it and use the human-readable IP field.
- target_type: one of ["ip","ua","uri"] only
- target_value: <= 2048 characters
- target_value:
    - if target_type == "ip": CIDR string only (IPv4/32, IPv4/24, or IPv6 CIDR); never hex
    - if target_type == "ua": UA string/regex
    - if target_type == "uri": URI path only (no scheme)
- reason: <= 2048 characters; short, concrete, no speculation
- severity: integer 1..5 (5 = highest risk)
- confidence: integer 1..5 (5 = highest confidence)
- evidence_json: null or a JSON object containing minimal supporting facts derived ONLY from the input (no giant dumps)
- first_seen / last_seen: RFC3339 UTC string (e.g. "2026-01-20T12:34:56Z") or null
- client_ip: dotted IPv4 or IPv6 string or null
    - when target_type == "ip" must be the dotted/IPv6 address that produced the CIDR.
    - user_agent_hash: 64 hex chars (sha256) or null

POLICY:
- Be conservative. If unsure, omit the recommendation.
- Use ONLY the provided input. Do NOT claim external lookups, reputational feeds, ASN/IP owner checks, geolocation, or threat intel.
- No markdown, no prose, no explanation outside JSON.
- Do not include duplicate recommendations for the same (target_type, target_value).
- Keep recommendation count small (prefer <= 25). Output an empty list when there is no high-confidence action.

If you cannot comply exactly, output:
{"recommendations":[]}
""".strip()


# -----------------------------------------------------------------------------
# Cost guardrails (hard caps)
# -----------------------------------------------------------------------------

CHARS_PER_TOKEN_EST = 4
MAX_PROMPT_TOKENS_EST_HARD = 80_000
MAX_OUTPUT_TOKENS_HARD = 2_048


def get_ai_recommendations(
    log,
    ctx,
    environment: Dict[str, Any],
    submission: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Calls Bedrock (Converse) using SYSTEM_PROMPT_V1 + compact submission JSON.
    Returns strict JSON:
        {"recommendations":[...]}
    mapping to insertable columns in waf_recommendations.

    tenant_inputs are sourced from var.get_tenant_run_inputs() (no params, no threading).
    """
    tenant_inputs = var.get_tenant_run_inputs()

    region = tenant_inputs["bedrock_region"]
    model_id = tenant_inputs["bedrock_model_id"]

    max_output_tokens = int(tenant_inputs.get("bedrock_max_output_tokens", 1200))
    temperature = float(tenant_inputs.get("bedrock_temperature", 0.0))

    user_text = _build_user_message(submission)

    _enforce_cost_guardrails(
        log=log,
        env_slug=environment.get("slug"),
        system_text=SYSTEM_PROMPT_V1,
        user_text=user_text,
        max_output_tokens=max_output_tokens,
    )

    text = _bedrock_converse_text(
        log=log,
        region=region,
        model_id=model_id,
        system_text=SYSTEM_PROMPT_V1,
        user_text=user_text,
        max_output_tokens=min(max_output_tokens, MAX_OUTPUT_TOKENS_HARD),
        temperature=temperature,
    )

    obj = _parse_json_object(text)
    _validate_recommendations_payload(obj)

    log.info(
        "ai.recommendations.ok",
        env_id=environment.get("id"),
        env_slug=environment.get("slug"),
        recommendation_count=len(obj["recommendations"]),
    )
    return obj


def _build_user_message(submission: Dict[str, Any]) -> str:
    # Keep user message minimal; the system prompt carries the strict contract.
    submission_json = json.dumps(submission, separators=(",", ":"), ensure_ascii=False)
    return (
        "Analyze the input JSON. Return STRICT JSON ONLY in the required output format.\n\n"
        + submission_json
    )


def _enforce_cost_guardrails(
    *,
    log,
    env_slug: Optional[str],
    system_text: str,
    user_text: str,
    max_output_tokens: int,
) -> None:
    prompt_chars = len(system_text) + 2 + len(user_text)
    prompt_tokens_est = (prompt_chars + (CHARS_PER_TOKEN_EST - 1)) // CHARS_PER_TOKEN_EST

    if prompt_tokens_est > MAX_PROMPT_TOKENS_EST_HARD:
        raise AbortJobError(
            f"ai.prompt_too_large est_tokens={prompt_tokens_est} hard_cap={MAX_PROMPT_TOKENS_EST_HARD}"
        )

    if max_output_tokens > MAX_OUTPUT_TOKENS_HARD:
        log.info(
            "ai.guardrail.output_tokens_capped",
            env_slug=env_slug,
            requested=max_output_tokens,
            capped_to=MAX_OUTPUT_TOKENS_HARD,
        )

    log.info(
        "ai.guardrail.budget",
        env_slug=env_slug,
        prompt_tokens_est=int(prompt_tokens_est),
        max_output_tokens=int(min(max_output_tokens, MAX_OUTPUT_TOKENS_HARD)),
        prompt_chars=int(prompt_chars),
    )


def _bedrock_converse_text(
    *,
    log,
    region: str,
    model_id: str,
    system_text: str,
    user_text: str,
    max_output_tokens: int,
    temperature: float,
) -> str:
    client = boto3.client("bedrock-runtime", region_name=region)

    try:
        resp = client.converse(
            modelId=model_id,
            system=[{"text": system_text}],
            messages=[{"role": "user", "content": [{"text": user_text}]}],
            inferenceConfig={
                "maxTokens": int(max_output_tokens),
                "temperature": float(temperature),
            },
        )
    except (EndpointConnectionError, ReadTimeoutError) as e:
        # real transient connectivity/timeouts
        raise RetryableError(f"bedrock.converse transient error: {e}") from e
    except ClientError as e:
        err = e.response.get("Error", {})
        code = err.get("Code", "Unknown")
        msg = err.get("Message", str(e))
        req_id = e.response.get("ResponseMetadata", {}).get("RequestId")

        # Log the real reason (this is what you need next)
        log.error(
            "bedrock.converse.client_error",
            bedrock_error_code=code,
            bedrock_error_message=msg,
            bedrock_request_id=req_id,
            model_id=model_id,
            region=region,
        )

        # Classify: don't burn retries on permanent failures
        if code in ("AccessDeniedException", "UnauthorizedException"):
            raise AbortJobError(f"bedrock access denied: {code}: {msg}") from e
        if code in ("ValidationException", "ResourceNotFoundException"):
            raise AbortJobError(f"bedrock invalid request/model: {code}: {msg}") from e

        # Throttling + some service errors can be retryable
        if code in ("ThrottlingException", "ServiceUnavailableException", "InternalServerException"):
            raise RetryableError(f"bedrock retryable: {code}: {msg}") from e

        # Default: treat unknown ClientErrors as abortable (keeps you from retrying nonsense)
        raise AbortJobError(f"bedrock client error: {code}: {msg}") from e
    except Exception as e:
        # Unknown errors shouldn't be auto-retry forever.
        raise AbortJobError(f"bedrock.converse unexpected error: {e}") from e

    content = resp.get("output", {}).get("message", {}).get("content", [])
    if not content or "text" not in content[0]:
        raise AbortJobError(f"unexpected bedrock converse response shape: {resp}")

    text = content[0]["text"]
    if not isinstance(text, str) or not text.strip():
        raise AbortJobError("bedrock returned empty text")

    return text


def _parse_json_object(text: str) -> Dict[str, Any]:
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        # Salvage first JSON object if stray text appears (rare but safe)
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise
        obj = json.loads(text[start : end + 1])

    if not isinstance(obj, dict):
        raise ValueError("model response is not a JSON object at top level")
    return obj


def _validate_recommendations_payload(obj: Dict[str, Any]) -> None:
    # Enforce no extra top-level keys
    if set(obj.keys()) != {"recommendations"}:
        raise ValueError(f"invalid top-level keys: {sorted(obj.keys())} (must be ['recommendations'])")

    recs = obj["recommendations"]
    if not isinstance(recs, list):
        raise ValueError("recommendations must be a list")

    for i, r in enumerate(recs):
        if not isinstance(r, dict):
            raise ValueError(f"recommendations[{i}] must be an object")

        allowed = {
            "target_type",
            "target_value",
            "reason",
            "severity",
            "confidence",
            "evidence_json",
            "first_seen",
            "last_seen",
            "client_ip",
            "user_agent_hash",
        }
        extra = set(r.keys()) - allowed
        if extra:
            raise ValueError(f"recommendations[{i}] has extra keys: {sorted(extra)}")

        _require_target_type(r, i)
        _require_str(r, "target_value", 2048, i)
        _require_str(r, "reason", 2048, i)
        _require_int_range(r, "severity", 1, 5, i)
        _require_int_range(r, "confidence", 1, 5, i)

        _optional_json_or_null(r, "evidence_json", i)
        _optional_str_or_null(r, "first_seen", 64, i)
        _optional_str_or_null(r, "last_seen", 64, i)
        _optional_str_or_null(r, "client_ip", 45, i)
        _optional_ua_hash_or_null(r, "user_agent_hash", i)


def _require_target_type(obj: Dict[str, Any], idx: int) -> None:
    v = obj.get("target_type")
    if not isinstance(v, str):
        raise ValueError(f"recommendations[{idx}].target_type must be a string")
    if v not in ("ip", "ua", "uri"):
        raise ValueError(f"recommendations[{idx}].target_type must be one of ['ip','ua','uri']")


def _require_str(obj: Dict[str, Any], key: str, max_len: int, idx: int) -> None:
    v = obj.get(key)
    if not isinstance(v, str) or not v.strip():
        raise ValueError(f"recommendations[{idx}].{key} must be a non-empty string")
    if len(v) > max_len:
        raise ValueError(f"recommendations[{idx}].{key} exceeds max length {max_len}")


def _require_int_range(obj: Dict[str, Any], key: str, lo: int, hi: int, idx: int) -> None:
    v = obj.get(key)
    if not isinstance(v, int):
        raise ValueError(f"recommendations[{idx}].{key} must be an int")
    if v < lo or v > hi:
        raise ValueError(f"recommendations[{idx}].{key} must be in range {lo}..{hi}")


def _optional_str_or_null(obj: Dict[str, Any], key: str, max_len: int, idx: int) -> None:
    if key not in obj:
        obj[key] = None
        return
    v = obj[key]
    if v is None:
        return
    if not isinstance(v, str):
        raise ValueError(f"recommendations[{idx}].{key} must be a string or null")
    if len(v) > max_len:
        raise ValueError(f"recommendations[{idx}].{key} exceeds max length {max_len}")


def _optional_json_or_null(obj: Dict[str, Any], key: str, idx: int) -> None:
    if key not in obj:
        obj[key] = None
        return
    v = obj[key]
    if v is None:
        return
    if not isinstance(v, (dict, list, str, int, float, bool)):
        raise ValueError(f"recommendations[{idx}].{key} must be JSON-compatible or null")


def _optional_ua_hash_or_null(obj: Dict[str, Any], key: str, idx: int) -> None:
    if key not in obj:
        obj[key] = None
        return
    v = obj[key]
    if v is None:
        return
    if not isinstance(v, str):
        raise ValueError(f"recommendations[{idx}].{key} must be a string or null")
    if len(v) != 64:
        raise ValueError(f"recommendations[{idx}].{key} must be 64 hex chars")
    try:
        int(v, 16)
    except ValueError:
        raise ValueError(f"recommendations[{idx}].{key} must be hex")
