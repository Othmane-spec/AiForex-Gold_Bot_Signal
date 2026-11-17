"""Structured application logging configuration."""

import json
import logging
import sys
from collections import deque
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Any


_DASHBOARD_LOG_LIMIT = 200
_dashboard_logs: deque[dict[str, Any]] = deque(maxlen=_DASHBOARD_LOG_LIMIT)
_dashboard_logs_lock = Lock()


class DashboardLogHandler(logging.Handler):
    """Keep a bounded, in-memory copy of safe operational log fields."""

    def emit(self, record: logging.LogRecord) -> None:
        """Store a log record for the authenticated dashboard endpoint."""
        try:
            entry = {
                "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
                "level": record.levelname,
                "logger": record.name,
                "message": record.getMessage(),
            }
            with _dashboard_logs_lock:
                _dashboard_logs.append(entry)
        except Exception:
            self.handleError(record)


class JsonFormatter(logging.Formatter):
    """Format log records as single-line JSON without secret values."""

    def format(self, record: logging.LogRecord) -> str:
        """Serialize the safe fields of a log record."""
        payload = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str, log_file: str = "logs/bot.log") -> None:
    """Configure the process root logger with the selected log level."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    log_path = Path(log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(JsonFormatter())
    dashboard_handler = DashboardLogHandler()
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
    """Return the newest bounded set of operational logs from all processes."""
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
                    entries.append(entry)
            if entries:
                return list(reversed(entries))
        except OSError:
            pass

    with _dashboard_logs_lock:
        return list(reversed(list(_dashboard_logs)[-limit:]))
