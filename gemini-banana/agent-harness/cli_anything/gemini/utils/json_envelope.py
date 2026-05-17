"""JSON envelope helpers — every machine-readable command emits one of these."""

from __future__ import annotations

import json
import sys
import time
from typing import Any


def envelope(command: str, result: Any, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "ok": True,
        "command": command,
        "result": result,
        "meta": meta or {},
    }


def error_envelope(
    command: str,
    error_type: str,
    message: str,
    retriable: bool = False,
    detail: Any = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "ok": False,
        "command": command,
        "error": {
            "type": error_type,
            "message": message,
            "retriable": retriable,
        },
    }
    if detail is not None:
        payload["error"]["detail"] = detail
    return payload


def emit(payload: dict[str, Any], stream=None) -> None:
    stream = stream if stream is not None else sys.stdout
    stream.write(json.dumps(payload, ensure_ascii=False, default=_default))
    stream.write("\n")
    stream.flush()


def _default(value: Any) -> Any:
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "__dict__"):
        return {k: v for k, v in vars(value).items() if not k.startswith("_")}
    return str(value)


class Timer:
    def __init__(self) -> None:
        self.start = time.perf_counter()

    def elapsed_ms(self) -> int:
        return int((time.perf_counter() - self.start) * 1000)
