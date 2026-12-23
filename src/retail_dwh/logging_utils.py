"""Small logging helper so every stage reports the same way."""
from __future__ import annotations

import logging
import sys

FORMAT = "%(asctime)s | %(levelname)-7s | %(message)s"


def get_logger(name: str = "retail_dwh", level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter(FORMAT, datefmt="%H:%M:%S"))
        logger.addHandler(handler)
    logger.setLevel(level)
    return logger
