"""
ai_engine.py
------------
Handles all communication with the OpenAI API through LangChain.
Sends extracted PDF text and receives structured DDR JSON in return.
"""

import logging
import os

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from openai import APIStatusError, AuthenticationError, RateLimitError

from prompts import (
    DDR_SYSTEM_PROMPT,
    DDR_USER_PROMPT_TEMPLATE,
    DDR_SINGLE_SOURCE_PROMPT_TEMPLATE,
)
from utils import parse_json_response, truncate_text

logger = logging.getLogger("ddr_generator.ai_engine")

# Model to use — change to a newer model slug here if needed
MODEL = "gpt-4o"

# Max chars sent per document to stay well within context limits (~180k tokens)
MAX_CHARS_PER_DOC = 40_000


def _build_image_manifest(
    inspection_images: list[dict] | None,
    thermal_images: list[dict] | None,
) -> str:
    """Return a prompt-friendly list of extracted image filenames and origins."""
    lines = []
    for images, report_name in (
        (inspection_images or [], "Inspection Report"),
        (thermal_images or [], "Thermal Report"),
    ):
        for image in images:
            filename = os.path.basename(image["path"])
            lines.append(f"- {filename} ({report_name}, page {image['page_num']})")

    if not lines:
        return "No images were extracted from either document."
    return "\n".join(lines)


def _get_client(max_tokens: int) -> ChatOpenAI:
    """
    Create and return a LangChain OpenAI chat client.
    Reads OPENAI_API_KEY from the environment (loaded by python-dotenv in app.py).

    Raises:
        EnvironmentError: if the API key is not set.
    """
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise EnvironmentError(
            "OPENAI_API_KEY is not set. "
            "Set OPENAI_API_KEY in .env."
        )
    return ChatOpenAI(
        model=MODEL,
        api_key=api_key,
        max_tokens=max_tokens,
    )


def generate_ddr(
    inspection_text: str,
    thermal_text: str,
    inspection_images: list[dict] | None = None,
    thermal_images: list[dict] | None = None,
    max_tokens: int = 4096,
) -> dict:
    """
    Call the OpenAI API to merge inspection + thermal report text
    into a structured DDR JSON object.

    Both texts are truncated to MAX_CHARS_PER_DOC before sending so we
    never exceed context limits, even for very long reports.

    Args:
        inspection_text: Raw text extracted from the Inspection Report PDF.
        thermal_text:    Raw text extracted from the Thermal Report PDF.
        inspection_images: Image records extracted from the Inspection Report PDF.
        thermal_images:    Image records extracted from the Thermal Report PDF.
        max_tokens:      Maximum tokens the model may use for its response.

    Returns:
        A dict parsed from the AI's JSON response.
        If parsing fails, the dict will contain an 'error' key with detail.
    """
    # Decide which prompt variant to use
    has_inspection = bool(inspection_text and inspection_text.strip())
    has_thermal = bool(thermal_text and thermal_text.strip())
    image_manifest = _build_image_manifest(inspection_images, thermal_images)

    if has_inspection and has_thermal:
        user_message = DDR_USER_PROMPT_TEMPLATE.format(
            inspection_text=truncate_text(inspection_text, MAX_CHARS_PER_DOC),
            thermal_text=truncate_text(thermal_text, MAX_CHARS_PER_DOC),
            image_manifest=image_manifest,
        )
        logger.info("Sending both reports to OpenAI (%s)", MODEL)

    elif has_inspection:
        logger.warning("Thermal report text is empty — using single-source prompt")
        user_message = DDR_SINGLE_SOURCE_PROMPT_TEMPLATE.format(
            source_type="Inspection Report",
            source_type_upper="INSPECTION REPORT",
            text=truncate_text(inspection_text, MAX_CHARS_PER_DOC),
            image_manifest=image_manifest,
        )

    elif has_thermal:
        logger.warning("Inspection report text is empty — using single-source prompt")
        user_message = DDR_SINGLE_SOURCE_PROMPT_TEMPLATE.format(
            source_type="Thermal Report",
            source_type_upper="THERMAL REPORT",
            text=truncate_text(thermal_text, MAX_CHARS_PER_DOC),
            image_manifest=image_manifest,
        )

    else:
        logger.error("Both report texts are empty — cannot generate DDR")
        return {"error": "No text could be extracted from either PDF."}

    try:
        client = _get_client(max_tokens)
        response = client.invoke([
            SystemMessage(content=DDR_SYSTEM_PROMPT),
            HumanMessage(content=user_message),
        ])

        raw_output = response.content
        usage = response.usage_metadata or {}
        logger.info(
            "OpenAI response received. Input tokens: %d | Output tokens: %d",
            usage.get("input_tokens", 0),
            usage.get("output_tokens", 0),
        )

        return parse_json_response(raw_output)

    except AuthenticationError:
        logger.error("Invalid OpenAI API key.")
        return {"error": "Invalid API key. Check your OPENAI_API_KEY in .env"}

    except RateLimitError:
        logger.error("OpenAI rate limit hit.")
        return {"error": "API rate limit reached. Please wait and try again."}

    except APIStatusError as exc:
        logger.error("OpenAI API error %s: %s", exc.status_code, exc)
        return {"error": f"API error: {exc}"}

    except Exception as exc:
        logger.exception("Unexpected error calling OpenAI API")
        return {"error": f"Unexpected error: {exc}"}


def validate_ddr_structure(ddr: dict) -> tuple[bool, list[str]]:
    """
    Check that a DDR dict contains the expected top-level keys.
    Returns (is_valid, list_of_missing_keys).

    This is a lightweight structural check — it does not validate field values.

    Args:
        ddr: Dictionary representing the parsed DDR.

    Returns:
        Tuple of (True, []) on success, or (False, [list of issues]) on failure.
    """
    required_keys = [
        "report_title",
        "property_address",
        "property_issue_summary",
        "overall_condition_rating",
        "areas",
        "priority_action_items",
        "additional_notes",
        "missing_or_unclear_information",
        "conclusion",
    ]
    missing = [k for k in required_keys if k not in ddr]

    if missing:
        logger.warning("DDR missing keys: %s", missing)
        return False, missing

    if not isinstance(ddr.get("areas"), list):
        return False, ["'areas' must be a list"]

    return True, []
