"""
utils.py
--------
Utility / helper functions shared across the DDR Generator project.
"""

import os
import json
import re
import logging
from datetime import datetime
from pathlib import Path

# ---------------------------------------------------------------------------
# Logging setup – call configure_logging() once at app start
# ---------------------------------------------------------------------------

def configure_logging(level: str = "INFO") -> logging.Logger:
    """
    Configure root logger with a readable format.
    Returns the root logger so callers can use it directly.
    """
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    return logging.getLogger("ddr_generator")


logger = logging.getLogger("ddr_generator")


# ---------------------------------------------------------------------------
# JSON helpers
# ---------------------------------------------------------------------------

def parse_json_response(raw: str) -> dict:
    """
    Attempt to parse a JSON string returned by the AI.
    Strips markdown code fences (```json … ```) if present,
    then parses the remainder.

    Returns a dict on success, or a dict with an 'error' key on failure.
    """
    # Remove optional ```json ... ``` wrapper
    clean = re.sub(r"```(?:json)?\s*", "", raw).strip().rstrip("`").strip()

    try:
        return json.loads(clean)
    except json.JSONDecodeError as exc:
        logger.error("JSON parse error: %s", exc)
        logger.debug("Raw AI output: %s", raw[:500])
        return {"error": f"Failed to parse AI response: {exc}", "raw": raw}


def save_json(data: dict, path: str) -> None:
    """
    Save a dictionary to a JSON file (pretty-printed, UTF-8).
    Creates parent directories if they don't exist.
    """
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    logger.debug("JSON saved to %s", path)


def load_json(path: str) -> dict:
    """
    Load and return a JSON file as a dict.
    Returns {} if the file does not exist.
    """
    if not os.path.exists(path):
        logger.warning("JSON file not found: %s", path)
        return {}
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


# ---------------------------------------------------------------------------
# File-system helpers
# ---------------------------------------------------------------------------

def ensure_dir(directory: str) -> str:
    """
    Create a directory (and parents) if it does not exist.
    Returns the directory path so callers can use it inline.
    """
    Path(directory).mkdir(parents=True, exist_ok=True)
    return directory


def generate_output_filename(prefix: str = "DDR_Report", ext: str = "pdf") -> str:
    """
    Generate a timestamped filename like  DDR_Report_20240115_143022.pdf
    Useful for saving reports without overwriting previous ones.
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{prefix}_{timestamp}.{ext}"


def get_output_path(filename: str, output_dir: str = "sample_outputs") -> str:
    """
    Join output_dir and filename, ensuring the directory exists.
    Returns the full path string.
    """
    ensure_dir(output_dir)
    return os.path.join(output_dir, filename)


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

def truncate_text(text: str, max_chars: int = 40_000) -> str:
    """
    Truncate text to max_chars to stay within API token limits.
    Adds a notice at the end when truncation occurs.
    """
    if len(text) <= max_chars:
        return text
    logger.warning("Text truncated from %d to %d chars", len(text), max_chars)
    return text[:max_chars] + "\n\n[... content truncated for processing ...]"


def clean_text(text: str) -> str:
    """
    Basic text cleaning:
    - Collapse runs of blank lines into a single blank line
    - Strip leading/trailing whitespace per line
    - Remove null bytes
    """
    if not text:
        return ""
    text = text.replace("\x00", "")                        # null bytes
    lines = [line.rstrip() for line in text.splitlines()]  # right-strip lines
    # Collapse 3+ blank lines → 2 blank lines
    cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(lines))
    return cleaned.strip()


def severity_colour(severity: str) -> tuple:
    """
    Return an (R, G, B) tuple for a given severity label.
    Used by report_builder.py to colour-code findings.
    """
    mapping = {
        "critical":      (0.80, 0.10, 0.10),   # dark red
        "high":          (0.90, 0.35, 0.05),   # orange-red
        "moderate":      (0.95, 0.70, 0.00),   # amber
        "low":           (0.20, 0.55, 0.20),   # green
        "informational": (0.20, 0.40, 0.75),   # blue
    }
    return mapping.get(severity.lower(), (0.4, 0.4, 0.4))   # grey fallback


def urgency_colour(urgency: str) -> tuple:
    """
    Return an (R, G, B) tuple for a given urgency label.
    Used by report_builder.py for priority action items.
    """
    mapping = {
        "immediate":      (0.80, 0.10, 0.10),
        "within 30 days": (0.90, 0.45, 0.05),
        "within 90 days": (0.95, 0.70, 0.00),
        "routine":        (0.20, 0.55, 0.20),
    }
    return mapping.get(urgency.lower(), (0.4, 0.4, 0.4))
