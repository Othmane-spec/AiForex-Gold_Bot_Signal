"""Structured application logging configuration with centralized secret redaction."""

import json
import logging
import re
import sys
from collections import deque
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Any

_DASHBOARD_LOG_LIMIT = 200
_dashboard_logs: deque[dict[str, Any]] = deque(maxlen=_DASHBOARD_LOG_LIMIT)
_dashboard_logs_lock = Lock()
_registered_secrets: set[str] = set()
_secrets_lock = Lock()

_REDACTED = "***REDACTED***"

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # Telegram Bot API URLs: https://api.telegram.org/bot123456:ABC...
    (re.compile(r"(bot)\d+:[A-Za-z0-9_-]{20,}"), r"\1" + _REDACTED),
    # PostgreSQL / database URLs with embedded passwords
    (
        re.compile(
            r"(postgres(?:ql)?(?:\+\w+)?://[^:/\s]+:)([^@\s]+)(@)",
            re.IGNORECASE,
        ),
        r"\1" + _REDACTED + r"\3",
    ),
    # HTTP Bearer tokens
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]+", re.IGNORECASE), r"\1" + _REDACTED),
    # Common AI / cloud API key prefixes
    (re.compile(r"\bnvapi-[A-Za-z0-9_-]{10,}"), _REDACTED),
    (re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{12,}"), _REDACTED),
    (re.compile(r"\bAIza[A-Za-z0-9_-]{20,}"), _REDACTED),
)


def register_secret_values(values: Iterable[str | None]) -> None:
    """Register runtime secret strings so they are always masked in logs."""
    with _secrets_lock:
        for val in values:
            if isinstance(val, str):
                stripped = val.strip()
                if len(stripped) >= 8:
                    _registered_secrets.add(stripped)


def redact_secrets(text: str, extra_secrets: Iterable[str] = ()) -> str:
    """Mask known token patterns and registered runtime secrets in log text."""
    if not text:
        return text
    result = text
    for pattern, replacement in _SECRET_PATTERNS:
        result = pattern.sub(replacement, result)

    with _secrets_lock:
        secrets_snapshot = list(_registered_secrets)
    for secret in extra_secrets:
        if isinstance(secret, str) and len(secret.strip()) >= 8:
            secrets_snapshot.append(secret.strip())

    for secret in secrets_snapshot:
        if secret in result:
            result = result.replace(secret, _REDACTED)
    return result


class RedactingFilter(logging.Filter):
    """Logging filter that redacts secrets from formatted messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Redact secrets in place if args contain sensitive values."""
        try:
            rendered = record.getMessage()
            redacted = redact_secrets(rendered)
            if redacted != rendered:
                record.msg = redacted
                record.args = ()
        except Exception:
            pass
        return True


class DashboardLogHandler(logging.Handler):
    """Keep a bounded, in-memory copy of safe operational log fields."""

    def emit(self, record: logging.LogRecord) -> None:
        """Store a redacted log record for the authenticated dashboard endpoint."""
        try:
            entry = {
                "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
                "level": record.levelname,
                "logger": record.name,
                "message": redact_secrets(record.getMessage()),
            }
            with _dashboard_logs_lock:
                _dashboard_logs.append(entry)
        except Exception:
            self.handleError(record)


class JsonFormatter(logging.Formatter):
    """Format log records as single-line JSON without secret values."""

    def format(self, record: logging.LogRecord) -> str:
        """Serialize the redacted fields of a log record."""
        payload = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_secrets(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = redact_secrets(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str, log_file: str = "logs/bot.log") -> None:
    """Configure the process root logger with centralized secret redaction."""
    try:
        from app.config import get_settings

        s = get_settings()
        register_secret_values(
            [
                s.nvidia_api_key.get_secret_value() if s.nvidia_api_key else None,
                s.openai_api_key.get_secret_value() if s.openai_api_key else None,
                s.anthropic_api_key.get_secret_value() if s.anthropic_api_key else None,
                s.gemini_api_key.get_secret_value() if s.gemini_api_key else None,
                s.telegram_bot_token.get_secret_value()
                if s.telegram_bot_token
                else None,
                s.dashboard_read_token.get_secret_value()
                if s.dashboard_read_token
                else None,
                s.dashboard_admin_token.get_secret_value()
                if s.dashboard_admin_token
                else None,
            ]
        )
    except Exception:
        pass

    redacting_filter = RedactingFilter()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(redacting_filter)
    log_path = Path(log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(JsonFormatter())
    file_handler.addFilter(redacting_filter)
    dashboard_handler = DashboardLogHandler()
    dashboard_handler.addFilter(redacting_filter)
    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.addHandler(file_handler)
    root_logger.addHandler(dashboard_handler)
    root_logger.setLevel(level)


def get_recent_logs(
    limit: int = 100,
    log_file: str = "logs/bot.log",
) -> list[dict[str, Any]]:
    """Return the newest bounded set of redacted operational logs."""
    log_path = Path(log_file)
    if log_path.is_file():
        try:
            lines = log_path.read_text(encoding="utf-8").splitlines()[-limit:]
            entries = []
            for line in lines:
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(entry, dict) and {
                    "timestamp",
                    "level",
                    "logger",
                    "message",
                }.issubset(entry):
                    entry["message"] = redact_secrets(str(entry["message"]))
                    if "exception" in entry and entry["exception"] is not None:
                        entry["exception"] = redact_secrets(str(entry["exception"]))
                    entries.append(entry)
            if entries:
                return list(reversed(entries))
        except OSError:
            pass

    with _dashboard_logs_lock:
        return list(reversed(list(_dashboard_logs)[-limit:]))
