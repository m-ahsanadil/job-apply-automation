"""Logging that writes to logs/app.log and mirrors events into the DB.

Use `log_event(...)` for domain events the dashboard should surface
(scrapes, matches, apply attempts). Plain `logging` still goes to the file.
"""
import logging
from logging.handlers import RotatingFileHandler

from .config import LOGS_DIR


def setup_logging() -> None:
    root = logging.getLogger()
    if any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        return  # already configured (uvicorn reload)

    root.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")

    file_handler = RotatingFileHandler(
        LOGS_DIR / "app.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)

    console = logging.StreamHandler()
    console.setFormatter(fmt)
    root.addHandler(console)


def log_event(category: str, message: str, detail: str = "", level: str = "INFO") -> None:
    """Write an event to both the log file and the logs table."""
    logging.getLogger(category).log(
        getattr(logging, level, logging.INFO), "%s %s", message, detail[:500]
    )
    try:
        # Local import to avoid a circular import at module load time.
        from .database import SessionLocal
        from .models import LogEntry

        db = SessionLocal()
        try:
            db.add(LogEntry(level=level, category=category, message=message, detail=detail))
            db.commit()
        finally:
            db.close()
    except Exception:  # logging must never take the app down
        logging.getLogger("logging").exception("failed to write log entry to DB")
