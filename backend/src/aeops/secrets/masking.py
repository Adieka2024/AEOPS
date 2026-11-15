"""Log masking: any known secret value is replaced with *** in every log record."""

from __future__ import annotations

import logging
from collections.abc import Callable

_getters: list[Callable[[], list[str]]] = []
_installed = False
_MASK = "***"


def install_log_masking(values: Callable[[], list[str]]) -> None:
    """Register a source of secret values; the record factory is wrapped only once."""
    global _installed
    _getters.append(values)
    if _installed:
        return
    old = logging.getLogRecordFactory()

    def factory(*args: object, **kwargs: object) -> logging.LogRecord:
        record = old(*args, **kwargs)  # type: ignore[arg-type]
        secrets = [v for g in _getters for v in g() if v and len(v) >= 4]
        if secrets:
            msg = record.getMessage()
            if any(s in msg for s in secrets):
                for s in secrets:
                    msg = msg.replace(s, _MASK)
                record.msg, record.args = msg, ()
        return record

    logging.setLogRecordFactory(factory)
    _installed = True


def mask(text: str, values: list[str]) -> str:
    for v in values:
        if v and len(v) >= 4:
            text = text.replace(v, _MASK)
    return text
