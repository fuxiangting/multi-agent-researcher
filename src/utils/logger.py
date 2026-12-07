"""Small, dependency-light logger used across the harness."""

from __future__ import annotations

import logging
import sys
from typing import Dict

_CONFIGURED: Dict[str, logging.Logger] = {}


def get_logger(name: str = "harness", level: str = "INFO") -> logging.Logger:
    """Return logger."""
    if name in _CONFIGURED:
        return _CONFIGURED[name]
    logger = logging.getLogger(name)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(
            logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s", "%H:%M:%S")
        )
        logger.addHandler(handler)
    logger.propagate = False
    _CONFIGURED[name] = logger
    return logger


def quiet() -> None:
    """Quiet."""
    for logger in _CONFIGURED.values():
        logger.setLevel(logging.WARNING)
