"""
extractor.py
============
Production-ready PDF text and image extractor for the Urbanroof DDR system.

Designed to be fully reusable: pass any PDF path and get back structured
text data or image files — no knowledge of inspection-specific content needed.

Libraries
---------
- pdfplumber  : text extraction (preserves layout, handles tables)
- PyMuPDF     : image extraction (fast, handles all embedded formats)

Public API
----------
  extract_text(pdf_path)                       → TextResult dict
  extract_images(pdf_path, output_folder)      → list[ImageRecord dict]
  extract_all(pdf_path, output_folder=None)    → CombinedResult dict
  cleanup_temp_images(folder)                  → None

Author  : Urbanroof Engineering
Version : 2.0.0
"""

# ---------------------------------------------------------------------------
# Standard library
# ---------------------------------------------------------------------------
import logging
import os
import re
import shutil
import unicodedata
from pathlib import Path
from typing import Optional

# ---------------------------------------------------------------------------
# Third-party
# ---------------------------------------------------------------------------
import pdfplumber          # pip install pdfplumber
import fitz                # pip install PyMuPDF  (imported as fitz)

# ---------------------------------------------------------------------------
# Module logger
# Inherits level from the root logger configured in app.py / ai_engine.py.
# If this module is used standalone, logging.basicConfig() will activate it.
# ---------------------------------------------------------------------------
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Images smaller than this (in either dimension) are considered decorative
# artefacts (bullets, rule lines, watermarks) and are skipped.
MIN_IMAGE_WIDTH  = 50   # pixels
MIN_IMAGE_HEIGHT = 50   # pixels

# DPI used when a page is rendered as a fallback image (no embedded images).
FALLBACK_RENDER_DPI = 150

# Extensions we will try to convert to PNG via a Pixmap round-trip.
# These are CMYK or palette-based formats that need colour-space conversion
# before Pillow / ReportLab can read them reliably.
NEEDS_CONVERSION_EXTENSIONS = {"cmyk", "jb2", "jpx"}

# ---------------------------------------------------------------------------
# Type aliases (Python 3.10 compatible)
# ---------------------------------------------------------------------------
#   PageRecord  : one page's text contribution
#   TextResult  : full return value of extract_text()
#   ImageRecord : one extracted image's metadata
#   CombinedResult : full return value of extract_all()


# ===========================================================================
#  SECTION 1 — TEXT EXTRACTION
# ===========================================================================

def extract_text(pdf_path: str) -> dict:
    """
    Extract all text from a PDF, page by page, using pdfplumber.

    pdfplumber is chosen over pypdf because it:
    - Preserves horizontal spacing / column layout
    - Surfaces tables as structured rows automatically
    - Handles most encoding edge-cases cleanly

    Parameters
    ----------
    pdf_path : str
        Absolute or relative path to a readable PDF file.

    Returns
    -------
    dict  with the following keys:

        "full_text"   : str   — all pages joined with newlines
        "pages"       : list  — one dict per page:
                            { "page_num": int (1-based),
                              "text":     str,
                              "has_text": bool }
        "page_count"  : int   — total pages in the document
        "char_count"  : int   — total characters in full_text
        "success"     : bool  — False only for fatal errors
        "warning"     : str   — non-fatal message (empty string if all OK)
        "error"       : str   — set on fatal failure, empty string otherwise

    Raises
    ------
    FileNotFoundError
        If pdf_path does not point to an existing file.
        (Raised rather than returned so callers can distinguish
        "file missing" from "PDF has no text".)

    Examples
    --------
    >>> result = extract_text("reports/inspection.pdf")
    >>> print(result["page_count"], "pages,", result["char_count"], "chars")
    >>> for p in result["pages"]:
    ...     print(f"Page {p['page_num']}: {p['text'][:80]}")
    """
    # ── Pre-flight: file existence ──────────────────────────────────────────
    _assert_file_exists(pdf_path)

    pdf_name = Path(pdf_path).name
    logger.info("[extract_text] Starting: %s", pdf_name)

    # Initialise result scaffold
    result: dict = {
        "full_text":  "",
        "pages":      [],
        "page_count": 0,
        "char_count": 0,
        "success":    True,
        "warning":    "",
        "error":      "",
    }

    try:
        with pdfplumber.open(pdf_path) as pdf:
            result["page_count"] = len(pdf.pages)
            logger.info("[extract_text] %s has %d pages", pdf_name, result["page_count"])

            all_page_texts: list[str] = []

            for page in pdf.pages:
                page_num = page.page_number  # pdfplumber uses 1-based numbering

                page_text, page_warning = _extract_page_text(page, page_num, pdf_name)

                if page_warning:
                    # Accumulate per-page warnings in the top-level warning field
                    result["warning"] += page_warning + " "

                result["pages"].append({
                    "page_num": page_num,
                    "text":     page_text,
                    "has_text": bool(page_text.strip()),
                })
                all_page_texts.append(f"[Page {page_num}]\n{page_text}")

            # Join all pages into one blob; callers that need full context use this
            result["full_text"] = "\n\n".join(all_page_texts).strip()
            result["char_count"] = len(result["full_text"])

            # Warn (but don't fail) when the whole document appears image-only
            if result["char_count"] == 0:
                result["warning"] = (
                    f"No machine-readable text found in '{pdf_name}'. "
                    "The PDF may be a scanned document. "
                    "Consider adding OCR (e.g. pytesseract) as a pre-processing step."
                )
                logger.warning("[extract_text] %s", result["warning"])

            logger.info(
                "[extract_text] Done — %d chars across %d pages",
                result["char_count"], result["page_count"],
            )

    except pdfplumber.pdfminer.pdfparser.PDFSyntaxError as exc:
        # pdfplumber surfaces corrupted / password-protected files this way
        result["success"] = False
        result["error"]   = f"PDF is corrupted or password-protected: {exc}"
        logger.error("[extract_text] %s — %s", pdf_name, result["error"])

    except Exception as exc:
        # Catch-all so callers never get an unhandled exception from this layer
        result["success"] = False
        result["error"]   = f"Unexpected error reading '{pdf_name}': {exc}"
        logger.exception("[extract_text] Unexpected error for %s", pdf_name)

    result["warning"] = result["warning"].strip()
    return result


def _extract_page_text(page, page_num: int, pdf_name: str) -> tuple[str, str]:
    """
    Extract and clean text from a single pdfplumber Page object.

    Also extracts any tables on the page and appends them as plain text
    so structured data (e.g. defect tables in inspection reports) is not lost.

    Parameters
    ----------
    page     : pdfplumber.page.Page
    page_num : int  — 1-based page number (for log messages)
    pdf_name : str  — filename (for log messages)

    Returns
    -------
    (text: str, warning: str)
        text    — cleaned page text (empty string if nothing extractable)
        warning — non-empty string if a recoverable error occurred
    """
    warning = ""
    parts:  list[str] = []

    # ── Raw text ─────────────────────────────────────────────────────────
    try:
        raw = page.extract_text() or ""
        if raw.strip():
            parts.append(raw)
    except Exception as exc:
        warning = f"Page {page_num} text extraction failed ({exc})."
        logger.warning("[extract_text] %s page %d text error: %s", pdf_name, page_num, exc)

    # ── Tables ───────────────────────────────────────────────────────────
    try:
        tables = page.extract_tables() or []
        if tables:
            table_text = _tables_to_plain_text(tables)
            if table_text.strip():
                parts.append(table_text)
    except Exception as exc:
        # Table extraction failure is non-fatal; plain text may still be fine
        logger.debug("[extract_text] %s page %d table error: %s", pdf_name, page_num, exc)

    combined = "\n".join(parts)
    return _clean_text(combined), warning


def _tables_to_plain_text(tables: list) -> str:
    """
    Convert pdfplumber table structures to readable plain text.

    Each row is pipe-separated.  None cells become empty strings.
    This gives the AI model clearly structured tabular data to work with.

    Parameters
    ----------
    tables : list[list[list[str|None]]]
        As returned by pdfplumber Page.extract_tables().

    Returns
    -------
    str — multi-line plain text representation of all tables.
    """
    lines: list[str] = []
    for t_idx, table in enumerate(tables, start=1):
        if not table:
            continue
        lines.append(f"[Table {t_idx}]")
        for row in table:
            cells = [str(cell).strip() if cell is not None else "" for cell in row]
            lines.append(" | ".join(cells))
        lines.append("")   # blank separator after each table
    return "\n".join(lines)


def _clean_text(text: str) -> str:
    """
    Normalise extracted text so the AI model receives clean input.

    Steps applied (in order):
    1. Remove null bytes and other control characters (keep \\n and \\t).
    2. Normalise Unicode to NFC (composed form) — fixes ligatures, accents.
    3. Strip leading / trailing whitespace from every line.
    4. Collapse runs of 3+ blank lines down to a single blank line.
    5. Strip leading / trailing whitespace from the whole string.

    Parameters
    ----------
    text : str

    Returns
    -------
    str — cleaned text
    """
    if not text:
        return ""

    # Remove control chars except newline (\n=10) and tab (\t=9)
    text = "".join(
        ch for ch in text
        if unicodedata.category(ch) != "Cc" or ch in ("\n", "\t")
    )

    # Unicode normalisation (NFC: composed canonical form)
    text = unicodedata.normalize("NFC", text)

    # Strip trailing whitespace per line (preserve indentation)
    lines = [line.rstrip() for line in text.splitlines()]

    # Collapse 3+ consecutive blank lines → 1 blank line
    cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(lines))

    return cleaned.strip()


# ===========================================================================
#  SECTION 2 — IMAGE EXTRACTION
# ===========================================================================

def extract_images(
    pdf_path:      str,
    output_folder: str,
    min_width:     int = MIN_IMAGE_WIDTH,
    min_height:    int = MIN_IMAGE_HEIGHT,
) -> list[dict]:
    """
    Extract all images from a PDF and save them to output_folder.

    Strategy (per page)
    -------------------
    1. Query the page for embedded image xrefs via ``page.get_images(full=True)``.
    2. For each xref, extract the raw image bytes via ``doc.extract_image(xref)``.
    3. If the image is in a colour-space that common viewers struggle with
       (CMYK, JBIG2, JPEG2000), convert it to RGB PNG via a Pixmap round-trip.
    4. If *no* embedded images exist on a page, render the whole page at
       FALLBACK_RENDER_DPI as a PNG — useful for pages that are purely raster
       (scanned pages, thermal heat maps embedded as page backgrounds).
    5. Images smaller than min_width × min_height are silently skipped (they
       are almost always decorative: bullets, logos, horizontal rules).

    Parameters
    ----------
    pdf_path      : str  — path to the source PDF.
    output_folder : str  — directory where images will be written.
                           Created automatically if it does not exist.
    min_width     : int  — minimum pixel width  to keep (default 50).
    min_height    : int  — minimum pixel height to keep (default 50).

    Returns
    -------
    list[dict]  — one dict per saved image:

        {
          "path":      str   — absolute path to the saved image file,
          "page_num":  int   — 1-based page number where the image was found,
          "img_index": int   — 0-based index among images on that page
                               (-1 for full-page renders),
          "width":     int   — image width  in pixels,
          "height":    int   — image height in pixels,
          "source":    str   — "embedded" | "page_render",
        }

    Returns an empty list (does NOT raise) if:
    - The PDF has no images at all.
    - All images are below the size threshold.
    - The PDF exists but fitz cannot parse any images.

    Raises
    ------
    FileNotFoundError
        If pdf_path does not point to an existing file.

    Examples
    --------
    >>> records = extract_images("reports/thermal.pdf", "temp_images/thermal")
    >>> for r in records:
    ...     print(r["page_num"], r["path"], f"{r['width']}x{r['height']}")
    """
    _assert_file_exists(pdf_path)

    pdf_name   = Path(pdf_path).stem          # e.g. "thermal_report"
    output_dir = Path(output_folder)
    output_dir.mkdir(parents=True, exist_ok=True)

    logger.info("[extract_images] Starting: %s → %s", Path(pdf_path).name, output_dir)

    records: list[dict] = []

    try:
        doc = fitz.open(pdf_path)
    except Exception as exc:
        logger.error("[extract_images] Cannot open '%s': %s", pdf_path, exc)
        return records   # empty list — caller decides how to handle

    try:
        total_pages = len(doc)
        logger.info("[extract_images] %d pages to scan", total_pages)

        for page_idx in range(total_pages):
            page_num  = page_idx + 1           # human-readable (1-based)
            page      = doc[page_idx]
            img_list  = page.get_images(full=True)

            if img_list:
                # ── Embedded images ─────────────────────────────────────
                for img_idx, img_info in enumerate(img_list):
                    record = _save_embedded_image(
                        doc        = doc,
                        img_info   = img_info,
                        output_dir = output_dir,
                        pdf_name   = pdf_name,
                        page_num   = page_num,
                        img_idx    = img_idx,
                        min_width  = min_width,
                        min_height = min_height,
                    )
                    if record:
                        records.append(record)
            else:
                # ── Fallback: render full page ──────────────────────────
                logger.debug(
                    "[extract_images] Page %d has no embedded images — rendering page",
                    page_num,
                )
                record = _render_page_to_image(
                    page       = page,
                    output_dir = output_dir,
                    pdf_name   = pdf_name,
                    page_num   = page_num,
                )
                if record:
                    records.append(record)

    finally:
        # Always close the fitz document, even if an exception occurred
        doc.close()

    if not records:
        logger.info(
            "[extract_images] No images found (or all below %dx%d px threshold) in '%s'",
            min_width, min_height, Path(pdf_path).name,
        )
    else:
        logger.info("[extract_images] Saved %d images to %s", len(records), output_dir)

    return records


def _save_embedded_image(
    doc:        fitz.Document,
    img_info:   tuple,
    output_dir: Path,
    pdf_name:   str,
    page_num:   int,
    img_idx:    int,
    min_width:  int,
    min_height: int,
) -> Optional[dict]:
    """
    Extract one embedded image from a fitz Document and save it to disk.

    The img_info tuple (from ``page.get_images(full=True)``) has this layout:
        [0] xref        — PDF object reference number
        [1] smask       — xref of soft-mask (transparency), 0 if none
        [2] width       — image width in pixels
        [3] height      — image height in pixels
        [4] bpc         — bits per component
        [5] colorspace  — colorspace name (e.g. "DeviceRGB")
        [6] alt_cs      — alternate colorspace name
        [7] name        — internal PDF name for this image
        [8] filter      — compression filter name (e.g. "DCTDecode" = JPEG)
        [9] referencer  — xref of referencing object

    Parameters
    ----------
    doc        : open fitz.Document
    img_info   : tuple as described above
    output_dir : Path to the directory where the image should be saved
    pdf_name   : stem of the source PDF (used in output filename)
    page_num   : 1-based page number
    img_idx    : 0-based image index on this page
    min_width  : minimum pixel width to keep
    min_height : minimum pixel height to keep

    Returns
    -------
    dict (ImageRecord) on success, or None if the image was skipped / failed.
    """
    xref   = img_info[0]
    width  = img_info[2]
    height = img_info[3]

    # ── Size filter ──────────────────────────────────────────────────────
    if width < min_width or height < min_height:
        logger.debug(
            "[extract_images] Skipping tiny image (xref=%d, %dx%d)", xref, width, height
        )
        return None

    try:
        image_data = doc.extract_image(xref)
        img_bytes  = image_data["image"]
        ext        = image_data.get("ext", "png").lower()
        colorspace = image_data.get("colorspace", 3)   # int: num components

        # ── Determine output filename ─────────────────────────────────
        out_filename = f"{pdf_name}_page_{page_num:03d}_img_{img_idx:03d}.png"
        out_path     = output_dir / out_filename

        # ── Colour-space conversion if needed ────────────────────────
        # CMYK (4-component), JBIG2, JPEG2000 can't be opened by most
        # downstream tools without first converting to RGB.
        needs_conversion = (
            ext in NEEDS_CONVERSION_EXTENSIONS
            or (isinstance(colorspace, int) and colorspace == 4)   # CMYK
        )

        if needs_conversion:
            logger.debug(
                "[extract_images] Converting xref=%d (ext=%s, cs=%s) → RGB PNG",
                xref, ext, colorspace,
            )
            pix = fitz.Pixmap(fitz.csRGB, fitz.Pixmap(img_bytes))
            pix.save(str(out_path))
            actual_w, actual_h = pix.width, pix.height
        else:
            # Write the raw bytes directly — already JPEG or PNG
            out_path.write_bytes(img_bytes)
            actual_w, actual_h = width, height

        logger.debug("[extract_images] Saved embedded image: %s", out_path.name)

        return {
            "path":      str(out_path.resolve()),
            "page_num":  page_num,
            "img_index": img_idx,
            "width":     actual_w,
            "height":    actual_h,
            "source":    "embedded",
        }

    except Exception as exc:
        logger.warning(
            "[extract_images] Failed to save image xref=%d (page %d): %s",
            xref, page_num, exc,
        )
        return None


def _render_page_to_image(
    page:       fitz.Page,
    output_dir: Path,
    pdf_name:   str,
    page_num:   int,
    dpi:        int = FALLBACK_RENDER_DPI,
) -> Optional[dict]:
    """
    Render a whole PDF page as a PNG raster image.

    Used as a fallback when a page contains no extractable embedded images
    (common for thermal heat-map pages or scanned pages where the entire
    page IS the image).

    Parameters
    ----------
    page       : fitz.Page to render
    output_dir : Path — where to save the output PNG
    pdf_name   : str  — source PDF stem (used in filename)
    page_num   : int  — 1-based page number
    dpi        : int  — render resolution (150 balances quality vs. file size)

    Returns
    -------
    dict (ImageRecord) on success, or None on failure.
    """
    try:
        # fitz uses a transformation matrix; 72 dpi is the PDF base resolution
        scale  = dpi / 72.0
        matrix = fitz.Matrix(scale, scale)
        pix    = page.get_pixmap(matrix=matrix, alpha=False)

        out_filename = f"{pdf_name}_page_{page_num:03d}_img_000.png"
        out_path     = output_dir / out_filename
        pix.save(str(out_path))

        logger.debug("[extract_images] Rendered page %d → %s", page_num, out_path.name)

        return {
            "path":      str(out_path.resolve()),
            "page_num":  page_num,
            "img_index": -1,       # -1 signals "whole-page render"
            "width":     pix.width,
            "height":    pix.height,
            "source":    "page_render",
        }

    except Exception as exc:
        logger.warning(
            "[extract_images] Page render failed (page %d): %s", page_num, exc
        )
        return None


# ===========================================================================
#  SECTION 3 — COMBINED EXTRACTION
# ===========================================================================

def extract_all(
    pdf_path:      str,
    output_folder: Optional[str] = None,
) -> dict:
    """
    Convenience wrapper that runs both text and image extraction on one PDF.

    Parameters
    ----------
    pdf_path      : str           — path to the PDF file.
    output_folder : str | None    — directory for extracted images.
                                    Defaults to ``temp_images/<pdf_stem>/``.

    Returns
    -------
    dict with keys:

        "pdf_path"      : str           — as supplied
        "pdf_name"      : str           — filename only
        "page_count"    : int
        "text"          : dict          — full output of extract_text()
        "images"        : list[dict]    — full output of extract_images()
        "image_count"   : int
        "image_folder"  : str           — where images were written
        "success"       : bool          — False if either extractor hit a fatal error
        "warnings"      : list[str]     — collected non-fatal messages
        "errors"        : list[str]     — collected fatal messages

    Raises
    ------
    FileNotFoundError
        If pdf_path does not point to an existing file.

    Examples
    --------
    >>> data = extract_all("reports/inspection.pdf")
    >>> print(data["text"]["full_text"][:200])
    >>> print(data["image_count"], "images extracted")
    >>> for img in data["images"]:
    ...     print(img["path"])
    """
    _assert_file_exists(pdf_path)

    pdf_stem = Path(pdf_path).stem
    pdf_name = Path(pdf_path).name

    # Default image output location mirrors the project convention
    if output_folder is None:
        output_folder = str(Path("temp_images") / pdf_stem)

    logger.info("[extract_all] Processing: %s", pdf_name)

    warnings: list[str] = []
    errors:   list[str] = []

    # ── Text ─────────────────────────────────────────────────────────────
    text_result = extract_text(pdf_path)
    if not text_result["success"]:
        errors.append(f"Text extraction: {text_result['error']}")
    if text_result["warning"]:
        warnings.append(f"Text: {text_result['warning']}")

    # ── Images ───────────────────────────────────────────────────────────
    try:
        image_records = extract_images(pdf_path, output_folder)
    except Exception as exc:
        image_records = []
        errors.append(f"Image extraction: {exc}")
        logger.error("[extract_all] Image extraction crashed for %s: %s", pdf_name, exc)

    overall_success = text_result["success"] and not errors

    result = {
        "pdf_path":     pdf_path,
        "pdf_name":     pdf_name,
        "page_count":   text_result["page_count"],
        "text":         text_result,
        "images":       image_records,
        "image_count":  len(image_records),
        "image_folder": output_folder,
        "success":      overall_success,
        "warnings":     warnings,
        "errors":       errors,
    }

    logger.info(
        "[extract_all] Done — %d pages | %d chars | %d images | success=%s",
        result["page_count"],
        text_result["char_count"],
        result["image_count"],
        result["success"],
    )
    return result


# ===========================================================================
#  SECTION 4 — CLEANUP
# ===========================================================================

def cleanup_temp_images(folder: str) -> None:
    """
    Delete a temporary image folder and all its contents.

    Safe to call even if the folder does not exist; logs a warning instead
    of raising.

    Parameters
    ----------
    folder : str — path to the directory to delete (must be a directory,
                   not a file — this function will NOT delete files).

    Returns
    -------
    None

    Examples
    --------
    >>> cleanup_temp_images("temp_images/inspection_report")
    # Entire directory tree removed from disk
    """
    target = Path(folder)

    if not target.exists():
        logger.warning("[cleanup] Folder does not exist, nothing to delete: %s", folder)
        return

    if not target.is_dir():
        logger.warning("[cleanup] Path is not a directory, skipping: %s", folder)
        return

    try:
        shutil.rmtree(target)
        logger.info("[cleanup] Deleted temp folder: %s", folder)
    except OSError as exc:
        logger.error("[cleanup] Could not delete '%s': %s", folder, exc)


# ===========================================================================
#  SECTION 5 — PRIVATE HELPERS
# ===========================================================================

def _assert_file_exists(pdf_path: str) -> None:
    """
    Raise FileNotFoundError with a descriptive message if pdf_path is not
    an existing regular file.

    Using a dedicated helper keeps the check DRY across all public functions.

    Parameters
    ----------
    pdf_path : str

    Raises
    ------
    FileNotFoundError
    """
    path = Path(pdf_path)
    if not path.exists():
        raise FileNotFoundError(
            f"PDF file not found: '{pdf_path}'. "
            "Check the path and ensure the file has not been moved or deleted."
        )
    if not path.is_file():
        raise FileNotFoundError(
            f"Path exists but is not a file: '{pdf_path}'."
        )