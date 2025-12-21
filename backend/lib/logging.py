#!/usr/bin/env python3
"""
SentinelWAF logging utilities (stdout only).

- Human logs for local; JSON logs for prod.
- Required base context: service, env, pipe.
- Optional base context: tenant, run_id, request_id.
- bind_context() for run/task-scoped fields (contextvars).
- BoundLogger wrapper supports log.info("msg", k=v, ...) event fields.
"""

from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from uuid import uuid4

_LOG_CONTEXT: ContextVar[Dict[str, Any]] = ContextVar("_LOG_CONTEXT", default={})


def bind_context(**fields: Any) -> None:
    current = dict(_LOG_CONTEXT.get())
    for k, v in fields.items():
        if v is not None:
            current[k] = v
    _LOG_CONTEXT.set(current)


def clear_context() -> None:
    _LOG_CONTEXT.set({})


def _ctx_snapshot() -> Dict[str, Any]:
    return dict(_LOG_CONTEXT.get())


def _utc_now_iso() -> str:
    dt = datetime.now(timezone.utc)
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")

def _utc_now_human() -> str:
    dt = datetime.now(timezone.utc)
    return dt.strftime("%m-%d %H:%M:%S")

_RESERVED = {"service", "env", "pipe", "tenant", "run_id", "request_id"}


class _ContextFilter(logging.Filter):
    def __init__(self, base_context: Dict[str, Any]):
        super().__init__()
        self._base_context = dict(base_context)

    def filter(self, record: logging.LogRecord) -> bool:
        # Merge base + bound context
        ctx = dict(self._base_context)
        ctx.update(_ctx_snapshot())

        # Inject reserved fields directly onto the record
        for k in _RESERVED:
            setattr(record, k, ctx.get(k))

        # Gather extra fields from bound context (non-reserved)
        ctx_extra = {k: v for k, v in ctx.items() if k not in _RESERVED}

        # Gather per-event fields (passed via BoundLogger as extra["_event_fields"])
        event_fields = getattr(record, "_event_fields", None)
        if not isinstance(event_fields, dict):
            event_fields = {}

        # Merge: per-event wins over bound context if same key
        merged = dict(ctx_extra)
        merged.update(event_fields)

        record._merged_fields = merged  # type: ignore[attr-defined]
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out: Dict[str, Any] = {
            "ts": _utc_now_iso(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }

        for k in ("service", "env", "pipe", "tenant", "run_id", "request_id"):
            v = getattr(record, k, None)
            if v not in (None, ""):
                out[k] = v

        merged = getattr(record, "_merged_fields", None)
        if isinstance(merged, dict) and merged:
            for k, v in merged.items():
                if k not in out:
                    out[k] = v

        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)

        return json.dumps(out, ensure_ascii=False, separators=(",", ":"))


class HumanFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        # ts = _utc_now_iso()
        ts = _utc_now_human()
        level = record.levelname

        ctx_parts = []
        for k, label in (
            ("env", "env"),
            ("pipe", "pipe"),
            ("tenant", "tenant"),
            ("run_id", "run"),
            ("request_id", "req"),
            ("service", "svc"),
        ):
            v = getattr(record, k, None)
            if v not in (None, ""):
                ctx_parts.append(f"{label}={v}")

        ctx = " ".join(ctx_parts)
        msg = record.getMessage()

        merged = getattr(record, "_merged_fields", None)
        extra_txt = ""
        if isinstance(merged, dict) and merged:
            items = [f"{k}={merged[k]}" for k in sorted(merged.keys())]
            extra_txt = " " + " ".join(items)

        # line = f"{ts} {level:<5} {record.name}"
        line = f"{ts} {level:<5}"
        if ctx:
            line += f" [{ctx}]"
        line += f" {msg}{extra_txt}"

        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)

        return line


@dataclass(frozen=True)
class LoggerConfig:
    service: str
    env: str
    pipe: str
    tenant: Optional[str]
    run_id: Optional[str]
    request_id: Optional[str]
    json_logs: bool
    level: int = logging.INFO


class BoundLogger:
    """
    Thin wrapper around stdlib logging.Logger that allows:
        log.info("msg", foo=1, bar="x")
    by translating event fields into logging 'extra'.
    """

    def __init__(self, logger: logging.Logger):
        self._log = logger

    def debug(self, msg: str, **fields: Any) -> None:
        self._emit(logging.DEBUG, msg, **fields)

    def info(self, msg: str, **fields: Any) -> None:
        self._emit(logging.INFO, msg, **fields)

    def warning(self, msg: str, **fields: Any) -> None:
        self._emit(logging.WARNING, msg, **fields)

    def error(self, msg: str, **fields: Any) -> None:
        self._emit(logging.ERROR, msg, **fields)

    def exception(self, msg: str, **fields: Any) -> None:
        # same as error + exc_info
        self._log.error(msg, exc_info=True, extra={"_event_fields": fields})

    def _emit(self, level: int, msg: str, **fields: Any) -> None:
        self._log.log(level, msg, extra={"_event_fields": fields})


def get_logger(
    *,
    service: str,
    env: str,
    pipe: str,
    tenant: Optional[str] = None,
    run_id: Optional[str] = None,
    request_id: Optional[str] = None,
    json_logs: bool = False,
    level: int = logging.INFO,
) -> BoundLogger:
    _validate_required(service=service, env=env, pipe=pipe)

    if run_id is None:
        run_id = uuid4().hex[:10]
    
    cfg = LoggerConfig(
        service=service,
        env=env,
        pipe=pipe,
        tenant=tenant,
        run_id=run_id,
        request_id=request_id,
        json_logs=json_logs,
        level=level,
    )

    base_logger = logging.getLogger(cfg.service)
    base_logger.propagate = False
    base_logger.setLevel(cfg.level)

    _reset_handlers(base_logger)

    handler = logging.StreamHandler(stream=sys.stdout)
    handler.setLevel(cfg.level)
    handler.addFilter(
        _ContextFilter(
            base_context={
                "service": cfg.service,
                "env": cfg.env,
                "pipe": cfg.pipe,
                "tenant": cfg.tenant,
                "run_id": cfg.run_id,
                "request_id": cfg.request_id,
            }
        )
    )
    handler.setFormatter(JsonFormatter() if cfg.json_logs else HumanFormatter())
    base_logger.addHandler(handler)

    # Quiet common noise
    logging.getLogger("botocore").setLevel(logging.WARNING)
    logging.getLogger("boto3").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)

    return BoundLogger(base_logger)


def _validate_required(*, service: str, env: str, pipe: str) -> None:
    missing = []
    if not service:
        missing.append("service")
    if not env:
        missing.append("env")
    if not pipe:
        missing.append("pipe")
    if missing:
        raise ValueError(f"Missing required logging fields: {', '.join(missing)}")


def _reset_handlers(logger: logging.Logger) -> None:
    for h in list(logger.handlers):
        logger.removeHandler(h)
        try:
            h.close()
        except Exception:
            pass
