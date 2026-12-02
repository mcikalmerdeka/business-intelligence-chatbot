"""Centralized logging with console and file handlers."""

from __future__ import annotations

import logging
import sys

from .config import LOG_DIR


def setup_logger(
    name: str = "bi_chatbot",
    log_file: str | None = None,
    level: int = logging.INFO,
) -> logging.Logger:
    """Configure a logger once and return it unchanged on later calls."""
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    logger.setLevel(level)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(level)
    console_handler.setFormatter(
        logging.Formatter(
            "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    logger.addHandler(console_handler)

    log_path = LOG_DIR / "app.log" if log_file is None else log_file
    from pathlib import Path

    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(
        logging.Formatter(
            "%(asctime)s - %(name)s - %(levelname)s - %(funcName)s:%(lineno)d - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    logger.addHandler(file_handler)
    return logger


def get_logger(name: str | None = None) -> logging.Logger:
    """Return the app logger or a child logger."""
    if name:
        return logging.getLogger(f"bi_chatbot.{name}")
    return logging.getLogger("bi_chatbot")
