#!/usr/bin/env python3
"""
Transmogrify SentinelWAF compact candidates JSON -> human-readable JSON.

- Reads a compact candidates artifact (short keys) that includes a key-map (km).
- Produces an expanded version with normal key names, plus a few convenience fields.

Config is at the top (no CLI args).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict


# ======================
# CONFIG (edit these)
# ======================

IN_PATH = Path(r"backend/jobs/scratch/candidates_ai.json_dev_no_tenant_envwaf_1_4a29677952_20260121T191003Z.json")
OUT_PATH = Path(r"backend/ops/scratch/candidates_human_readable.json")

# If True, keep the original short-key JSON embedded in output under "_compact_source"
KEEP_COMPACT_SOURCE = False

# If True, add "target_value_dotted_ip" for IPv4-mapped IPv6 hex IPs.
ADD_DOTTED_IP_FOR_IPV4_MAPPED = True


def _deep_transform(obj: Any, km: Dict[str, str]) -> Any:
    """Recursively replace dict keys using the provided key-map."""
    if isinstance(obj, dict):
        out: Dict[str, Any] = {}
        for k, v in obj.items():
            nk = km.get(k, k) if isinstance(k, str) else k
            out[nk] = _deep_transform(v, km)
        return out
    if isinstance(obj, list):
        return [_deep_transform(x, km) for x in obj]
    return obj


def _hex32_to_dotted_ipv4_if_mapped(hex32: str) -> str | None:
    """If hex32 is an IPv4-mapped IPv6 (0000..ffff + 8 hex), return dotted IPv4."""
    if not isinstance(hex32, str) or not re.fullmatch(r"[0-9a-fA-F]{32}", hex32):
        return None
    h = hex32.lower()
    if h[:24] != "00000000000000000000ffff":
        return None
    v4hex = h[24:]
    ip_int = int(v4hex, 16)
    return ".".join(str((ip_int >> shift) & 0xFF) for shift in (24, 16, 8, 0))


def main() -> int:
    compact = json.loads(IN_PATH.read_text(encoding="utf-8"))
    km = compact.get("km") or {}

    expanded = _deep_transform(compact, km)

    # Remove compression metadata
    expanded.pop("key_map", None)

    # Apply op_map
    op_map = expanded.get("op_map") or {}
    candidates = expanded.get("candidates")
    if isinstance(candidates, list):
        for c in candidates:
            if not isinstance(c, dict):
                continue
            oc = c.get("operation_code")
            if isinstance(oc, str) and oc in op_map:
                c["operation"] = op_map[oc]

            if ADD_DOTTED_IP_FOR_IPV4_MAPPED and c.get("target_type") == "ip":
                tv = c.get("target_value")
                dotted = _hex32_to_dotted_ipv4_if_mapped(tv) if isinstance(tv, str) else None
                if dotted:
                    c["target_value_dotted_ip"] = dotted

    if KEEP_COMPACT_SOURCE:
        expanded["_compact_source"] = compact

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(expanded, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"Wrote: {OUT_PATH}")
    return 0


main()