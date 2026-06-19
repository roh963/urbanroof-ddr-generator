"""
report_builder.py
-----------------
Generates a professional PDF Detailed Diagnostic Report (DDR)
from the structured JSON produced by ai_engine.py.

Uses ReportLab's Platypus (high-level) API for clean multi-page layout.
Images extracted from the source PDFs are embedded inline.
"""

import logging
import os
from datetime import datetime
from typing import Optional

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm, mm
from reportlab.platypus import (
    HRFlowable,
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from utils import severity_colour, urgency_colour

logger = logging.getLogger("ddr_generator.report_builder")

# ---------------------------------------------------------------------------
# Brand colours (Urbanroof palette)
# ---------------------------------------------------------------------------
BRAND_NAVY   = colors.HexColor("#1A2E4A")
BRAND_TEAL   = colors.HexColor("#00A99D")
BRAND_LIGHT  = colors.HexColor("#F4F7FB")
BRAND_GREY   = colors.HexColor("#6B7280")
BRAND_WHITE  = colors.white
BRAND_BLACK  = colors.HexColor("#1F2937")

PAGE_W, PAGE_H = A4
MARGIN = 2 * cm


# ---------------------------------------------------------------------------
# Style factory
# ---------------------------------------------------------------------------

def _build_styles() -> dict:
    """
    Create and return a dictionary of custom ParagraphStyle objects
    used throughout the report.
    """
    base = getSampleStyleSheet()

    styles = {
        "cover_company": ParagraphStyle(
            "cover_company",
            fontSize=11, textColor=BRAND_TEAL,
            alignment=TA_CENTER, fontName="Helvetica-Bold", spaceAfter=4,
        ),
        "cover_title": ParagraphStyle(
            "cover_title",
            fontSize=26, textColor=BRAND_WHITE,
            alignment=TA_CENTER, fontName="Helvetica-Bold", spaceAfter=10,
            leading=32,
        ),
        "cover_subtitle": ParagraphStyle(
            "cover_subtitle",
            fontSize=13, textColor=BRAND_LIGHT,
            alignment=TA_CENTER, fontName="Helvetica", spaceAfter=6,
        ),
        "cover_meta": ParagraphStyle(
            "cover_meta",
            fontSize=10, textColor=BRAND_LIGHT,
            alignment=TA_CENTER, fontName="Helvetica",
        ),
        "section_heading": ParagraphStyle(
            "section_heading",
            fontSize=14, textColor=BRAND_WHITE,
            fontName="Helvetica-Bold", alignment=TA_LEFT,
            spaceBefore=0, spaceAfter=0,
        ),
        "finding_title": ParagraphStyle(
            "finding_title",
            fontSize=10, textColor=BRAND_BLACK,
            fontName="Helvetica-Bold", spaceBefore=4, spaceAfter=2,
        ),
        "body": ParagraphStyle(
            "body",
            fontSize=9, textColor=BRAND_BLACK,
            fontName="Helvetica", leading=13, spaceAfter=4,
        ),
        "body_italic": ParagraphStyle(
            "body_italic",
            fontSize=9, textColor=BRAND_GREY,
            fontName="Helvetica-Oblique", leading=13, spaceAfter=4,
        ),
        "label": ParagraphStyle(
            "label",
            fontSize=8, textColor=BRAND_GREY,
            fontName="Helvetica-Bold", spaceAfter=1,
        ),
        "footer": ParagraphStyle(
            "footer",
            fontSize=7, textColor=BRAND_GREY,
            fontName="Helvetica", alignment=TA_CENTER,
        ),
        "page_heading": ParagraphStyle(
            "page_heading",
            fontSize=17, textColor=BRAND_NAVY,
            fontName="Helvetica-Bold", spaceBefore=6, spaceAfter=4,
        ),
        "summary_text": ParagraphStyle(
            "summary_text",
            fontSize=10, textColor=BRAND_BLACK,
            fontName="Helvetica", leading=15, spaceAfter=6,
        ),
        "rating_label": ParagraphStyle(
            "rating_label",
            fontSize=11, textColor=BRAND_NAVY,
            fontName="Helvetica-Bold", alignment=TA_CENTER,
        ),
    }
    return styles


# ---------------------------------------------------------------------------
# Cover page
# ---------------------------------------------------------------------------

def _cover_page(story: list, ddr: dict, styles: dict) -> None:
    """
    Build the cover page elements and append them to the story list.

    The cover uses a full-width colour band for the title, then
    property metadata below.
    """
    # Top spacer
    story.append(Spacer(1, 3 * cm))

    # Navy banner (simulated via a Table with background colour)
    title_text = ddr.get("report_title", "Detailed Diagnostic Report")
    address    = ddr.get("property_address", "Property Address Not Specified")
    date_str   = ddr.get("inspection_date", datetime.now().strftime("%B %d, %Y"))
    prepared   = ddr.get("prepared_by", "Urbanroof Inspection Services")

    banner_data = [
        [Paragraph("URBANROOF", styles["cover_company"])],
        [Paragraph(title_text.upper(), styles["cover_title"])],
        [Spacer(1, 6)],
        [Paragraph(address, styles["cover_subtitle"])],
        [Paragraph(f"Inspection Date: {date_str}", styles["cover_meta"])],
        [Paragraph(f"Prepared by: {prepared}", styles["cover_meta"])],
    ]
    banner = Table(
        banner_data,
        colWidths=[PAGE_W - 2 * MARGIN],
    )
    banner.setStyle(TableStyle([
        ("BACKGROUND",  (0, 0), (-1, -1), BRAND_NAVY),
        ("TOPPADDING",  (0, 0), (-1, -1), 14),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 14),
        ("LEFTPADDING",  (0, 0), (-1, -1), 20),
        ("RIGHTPADDING", (0, 0), (-1, -1), 20),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [BRAND_NAVY]),
    ]))
    story.append(banner)
    story.append(Spacer(1, 1 * cm))

    # Overall condition rating badge
    rating = ddr.get("overall_condition_rating", "")
    if rating:
        rating_colour = _rating_colour(rating)
        rating_table = Table(
            [[Paragraph(f"Overall Condition: {rating.upper()}", styles["rating_label"])]],
            colWidths=[PAGE_W - 2 * MARGIN],
        )
        rating_table.setStyle(TableStyle([
            ("BACKGROUND",    (0, 0), (-1, -1), rating_colour),
            ("TOPPADDING",    (0, 0), (-1, -1), 10),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ("ROUNDEDCORNERS", [4]),
        ]))
        story.append(rating_table)

    story.append(PageBreak())


def _rating_colour(rating: str):
    """Map an overall condition rating string to a reportlab colour."""
    mapping = {
        "excellent": colors.HexColor("#D1FAE5"),
        "good":      colors.HexColor("#DCFCE7"),
        "fair":      colors.HexColor("#FEF9C3"),
        "poor":      colors.HexColor("#FEE2E2"),
        "critical":  colors.HexColor("#FCA5A5"),
    }
    return mapping.get(rating.lower(), colors.HexColor("#E5E7EB"))


# ---------------------------------------------------------------------------
# Property Issue Summary
# ---------------------------------------------------------------------------

def _property_issue_summary(story: list, ddr: dict, styles: dict) -> None:
    """
    Append the Property Issue Summary section to the story.
    """
    story.append(Paragraph("Property Issue Summary", styles["page_heading"]))
    story.append(HRFlowable(width="100%", thickness=2, color=BRAND_TEAL, spaceAfter=8))

    summary = ddr.get("property_issue_summary", "Not Available")
    story.append(Paragraph(summary, styles["summary_text"]))
    story.append(Spacer(1, 0.4 * cm))


# ---------------------------------------------------------------------------
# Section findings
# ---------------------------------------------------------------------------

def _section_heading_flowable(title: str, styles: dict):
    """
    Return a Table that renders as a teal heading bar with white text.
    Using a Table here lets us set the background colour cleanly.
    """
    t = Table(
        [[Paragraph(title.upper(), styles["section_heading"])]],
        colWidths=[PAGE_W - 2 * MARGIN],
    )
    t.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, -1), BRAND_TEAL),
        ("TOPPADDING",    (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING",   (0, 0), (-1, -1), 8),
    ]))
    return t


def _finding_table(finding: dict, styles: dict):
    """
    Render a single finding as a bordered table with:
      - Left colour strip indicating severity
      - Description, evidence, root cause, and recommended action fields
    """
    severity            = finding.get("severity", "Informational")
    item                = finding.get("item", "Finding")
    description         = finding.get("description", "")
    probable_root_cause = finding.get("probable_root_cause", "Not Available")
    severity_reasoning  = finding.get("severity_reasoning", "Not Available")
    source              = finding.get("source", "")
    conflict_note       = finding.get("conflict_note", "")
    recommended_action  = finding.get("recommended_action", "")

    sev_r, sev_g, sev_b = severity_colour(severity)
    sev_colour = colors.Color(sev_r, sev_g, sev_b)

    content_paras = [
        Paragraph(item, styles["finding_title"]),
        Paragraph(description, styles["body"]),
        Paragraph("Probable Root Cause", styles["label"]),
        Paragraph(probable_root_cause, styles["body"]),
        Paragraph("Severity Reasoning", styles["label"]),
        Paragraph(severity_reasoning, styles["body"]),
    ]
    if source:
        content_paras.append(Paragraph(f"Source: {source}", styles["label"]))
    if conflict_note:
        content_paras.append(Paragraph("Conflict Note", styles["label"]))
        content_paras.append(Paragraph(conflict_note, styles["body"]))
    if recommended_action:
        content_paras.append(Paragraph("Recommended Action", styles["label"]))
        content_paras.append(Paragraph(recommended_action, styles["body"]))

    # Severity badge cell
    badge_text = Paragraph(severity.upper(), ParagraphStyle(
        "badge", fontSize=8, textColor=BRAND_WHITE,
        fontName="Helvetica-Bold", alignment=TA_CENTER,
    ))
    badge_cell = Table([[badge_text]], colWidths=[1.4 * cm])
    badge_cell.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, -1), sev_colour),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",    (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))

    row_table = Table(
        [[badge_cell, content_paras]],
        colWidths=[1.6 * cm, PAGE_W - 2 * MARGIN - 1.6 * cm],
    )
    row_table.setStyle(TableStyle([
        ("VALIGN",       (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING",  (1, 0), (1, 0), 8),
        ("BOX",          (0, 0), (-1, -1), 0.5, colors.HexColor("#D1D5DB")),
        ("BACKGROUND",   (0, 0), (-1, -1), BRAND_LIGHT),
        ("TOPPADDING",   (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 6),
    ]))
    return row_table


def _resolve_finding_image(
    finding: dict,
    image_lookup: dict[str, str],
    inspection_lookup: dict[str, str],
    thermal_lookup: dict[str, str],
) -> str | None:
    """Resolve a manifest filename, preferring the finding's source report."""
    filename = finding.get("image_filename", "")
    if not filename or filename == "Image Not Available":
        return None

    source = finding.get("source", "")
    if source == "Inspection Report":
        return inspection_lookup.get(filename) or image_lookup.get(filename)
    if source == "Thermal Report":
        return thermal_lookup.get(filename) or image_lookup.get(filename)
    return image_lookup.get(filename)


def _append_finding_image(
    story: list,
    finding: dict,
    image_path: str | None,
    styles: dict,
) -> None:
    """Append a finding image or the required unavailable caption."""
    filename = finding.get("image_filename", "")
    if image_path and os.path.exists(image_path):
        try:
            image_width = (PAGE_W - 2 * MARGIN) * 0.6
            story.append(Image(
                image_path,
                width=image_width,
                height=7 * cm,
                kind="proportional",
            ))
            story.append(Paragraph(filename, styles["label"]))
            return
        except Exception as exc:
            logger.warning("Could not load finding image %s: %s", image_path, exc)

    story.append(Paragraph("Image Not Available", styles["body_italic"]))


def _area_findings(
    story: list,
    ddr: dict,
    styles: dict,
    image_lookup: dict[str, str],
    inspection_lookup: dict[str, str],
    thermal_lookup: dict[str, str],
) -> None:
    """
    Loop over all areas and their findings, appending formatted flowables.
    """
    areas = ddr.get("areas", [])
    if not areas:
        story.append(Paragraph("No area-wise observations found.", styles["body"]))
        return

    for area in areas:
        title    = area.get("area_name", "Area")
        findings = area.get("findings", [])

        story.append(Spacer(1, 0.3 * cm))
        story.append(_section_heading_flowable(title, styles))
        story.append(Spacer(1, 0.15 * cm))

        if not findings:
            story.append(Paragraph("No findings recorded for this area.", styles["body_italic"]))
            continue

        for finding in findings:
            story.append(_finding_table(finding, styles))
            image_path = _resolve_finding_image(
                finding,
                image_lookup,
                inspection_lookup,
                thermal_lookup,
            )
            _append_finding_image(story, finding, image_path, styles)
            story.append(Spacer(1, 0.15 * cm))


# ---------------------------------------------------------------------------
# Thermal highlights
# ---------------------------------------------------------------------------

def _thermal_highlights(story: list, ddr: dict, styles: dict) -> None:
    """
    Render the Thermal Highlights section as a table with teal accented rows.
    """
    highlights = ddr.get("thermal_highlights", [])
    if not highlights:
        return

    story.append(PageBreak())
    story.append(Paragraph("Thermal Imaging Highlights", styles["page_heading"]))
    story.append(HRFlowable(width="100%", thickness=2, color=BRAND_TEAL, spaceAfter=8))

    header = ["Area", "Observation", "Implication"]
    rows   = [header]

    for h in highlights:
        rows.append([
            h.get("area", ""),
            h.get("observation", ""),
            h.get("implication", ""),
        ])

    col_w = (PAGE_W - 2 * MARGIN) / 3
    t = Table(rows, colWidths=[col_w, col_w, col_w], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, 0),  BRAND_NAVY),
        ("TEXTCOLOR",     (0, 0), (-1, 0),  BRAND_WHITE),
        ("FONTNAME",      (0, 0), (-1, 0),  "Helvetica-Bold"),
        ("FONTSIZE",      (0, 0), (-1, 0),  9),
        ("ROWBACKGROUNDS",(0, 1), (-1, -1), [BRAND_WHITE, BRAND_LIGHT]),
        ("FONTSIZE",      (0, 1), (-1, -1), 8),
        ("VALIGN",        (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING",    (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING",   (0, 0), (-1, -1), 6),
        ("GRID",          (0, 0), (-1, -1), 0.4, colors.HexColor("#D1D5DB")),
    ]))
    story.append(t)
    story.append(Spacer(1, 0.5 * cm))


# ---------------------------------------------------------------------------
# Priority action items
# ---------------------------------------------------------------------------

def _priority_actions(story: list, ddr: dict, styles: dict) -> None:
    """
    Render the Priority Action Items section as a numbered table
    with urgency colour-coding.
    """
    actions = ddr.get("priority_action_items", [])
    if not actions:
        return

    story.append(Spacer(1, 0.3 * cm))
    story.append(Paragraph("Priority Action Items", styles["page_heading"]))
    story.append(HRFlowable(width="100%", thickness=2, color=BRAND_TEAL, spaceAfter=8))

    header = ["#", "Action Required", "Urgency"]
    rows   = [header]

    for item in actions:
        rows.append([
            str(item.get("priority", "")),
            item.get("action", ""),
            item.get("urgency", ""),
        ])

    avail = PAGE_W - 2 * MARGIN
    t = Table(rows, colWidths=[0.8 * cm, avail - 0.8 * cm - 3 * cm, 3 * cm], repeatRows=1)

    style_cmds = [
        ("BACKGROUND",  (0, 0), (-1, 0), BRAND_NAVY),
        ("TEXTCOLOR",   (0, 0), (-1, 0), BRAND_WHITE),
        ("FONTNAME",    (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",    (0, 0), (-1, 0), 9),
        ("ALIGN",       (0, 0), (0, -1), "CENTER"),
        ("FONTSIZE",    (0, 1), (-1, -1), 8),
        ("VALIGN",      (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",  (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("GRID",        (0, 0), (-1, -1), 0.4, colors.HexColor("#D1D5DB")),
    ]

    # Colour urgency cells
    for row_idx, item in enumerate(actions, start=1):
        urgency = item.get("urgency", "")
        u_r, u_g, u_b = urgency_colour(urgency)
        style_cmds.append(
            ("BACKGROUND", (2, row_idx), (2, row_idx), colors.Color(u_r, u_g, u_b, alpha=0.25))
        )

    t.setStyle(TableStyle(style_cmds))
    story.append(t)
    story.append(Spacer(1, 0.5 * cm))


# ---------------------------------------------------------------------------
# Extracted images gallery
# ---------------------------------------------------------------------------

def _image_gallery(story: list, image_paths: list[str], styles: dict) -> None:
    """
    Embed extracted images in a two-column gallery at the end of the report.

    Images that cannot be opened (corrupted, unsupported format) are silently
    skipped — this prevents a single bad image from crashing the report build.

    Args:
        story:       ReportLab story list to append flowables to.
        image_paths: List of file paths returned by extractor.py.
        styles:      Dict of ParagraphStyle objects.
    """
    if not image_paths:
        return

    story.append(PageBreak())
    story.append(Paragraph("Other Extracted Images", styles["page_heading"]))
    story.append(HRFlowable(width="100%", thickness=2, color=BRAND_TEAL, spaceAfter=8))

    avail_w = PAGE_W - 2 * MARGIN
    img_w   = avail_w / 2 - 0.3 * cm   # two columns with a small gap
    img_h   = 6 * cm                    # fixed height; ReportLab will scale

    valid_imgs = []
    for path in image_paths:
        if not os.path.exists(path):
            logger.debug("Image path not found, skipping: %s", path)
            continue
        try:
            img = Image(path, width=img_w, height=img_h, kind="proportional")
            caption = os.path.basename(path)
            valid_imgs.append((img, caption))
        except Exception as exc:
            logger.warning("Could not load image %s: %s", path, exc)

    if not valid_imgs:
        story.append(Paragraph("No images could be loaded.", styles["body_italic"]))
        return

    # Pair images into rows of 2
    for i in range(0, len(valid_imgs), 2):
        pair = valid_imgs[i : i + 2]
        cells = []
        for img, caption in pair:
            cell_content = [img, Paragraph(caption, styles["label"])]
            cells.append(cell_content)

        # Pad to 2 cells if odd number of images
        if len(cells) == 1:
            cells.append([Spacer(1, 0)])

        row_table = Table([cells], colWidths=[img_w + 0.3 * cm, img_w + 0.3 * cm])
        row_table.setStyle(TableStyle([
            ("VALIGN",       (0, 0), (-1, -1), "TOP"),
            ("ALIGN",        (0, 0), (-1, -1), "CENTER"),
            ("TOPPADDING",   (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING",(0, 0), (-1, -1), 4),
        ]))
        story.append(row_table)
        story.append(Spacer(1, 0.2 * cm))


# ---------------------------------------------------------------------------
# Additional Notes
# ---------------------------------------------------------------------------

def _bulleted_list(story: list, items: list[str], styles: dict, empty_message: str) -> None:
    """Render a list of strings as bullet points, or an italic empty-state message."""
    if not items:
        story.append(Paragraph(empty_message, styles["body_italic"]))
        return
    for item in items:
        story.append(Paragraph(f"•  {item}", styles["body"]))


def _additional_notes(story: list, ddr: dict, styles: dict) -> None:
    """
    Append the Additional Notes section.
    """
    notes = ddr.get("additional_notes", [])

    story.append(Spacer(1, 0.3 * cm))
    story.append(Paragraph("Additional Notes", styles["page_heading"]))
    story.append(HRFlowable(width="100%", thickness=2, color=BRAND_TEAL, spaceAfter=8))
    _bulleted_list(story, notes, styles, "No additional notes.")
    story.append(Spacer(1, 0.3 * cm))


# ---------------------------------------------------------------------------
# Missing or Unclear Information
# ---------------------------------------------------------------------------

def _missing_information(story: list, ddr: dict, styles: dict) -> None:
    """
    Append the Missing or Unclear Information section.
    """
    missing = ddr.get("missing_or_unclear_information", [])

    story.append(Spacer(1, 0.3 * cm))
    story.append(Paragraph("Missing or Unclear Information", styles["page_heading"]))
    story.append(HRFlowable(width="100%", thickness=2, color=BRAND_TEAL, spaceAfter=8))
    _bulleted_list(story, missing, styles, "No missing or unclear information identified.")
    story.append(Spacer(1, 0.3 * cm))


# ---------------------------------------------------------------------------
# Conclusion
# ---------------------------------------------------------------------------

def _conclusion(story: list, ddr: dict, styles: dict) -> None:
    """
    Append the Conclusion section.
    """
    conclusion = ddr.get("conclusion", "")
    if not conclusion:
        return

    story.append(Spacer(1, 0.3 * cm))
    story.append(Paragraph("Conclusion", styles["page_heading"]))
    story.append(HRFlowable(width="100%", thickness=2, color=BRAND_TEAL, spaceAfter=8))
    story.append(Paragraph(conclusion, styles["summary_text"]))


# ---------------------------------------------------------------------------
# Header / footer canvas callbacks
# ---------------------------------------------------------------------------

def _on_page(canvas_obj, doc):
    """
    Called by ReportLab on every page (except the cover).
    Draws header and footer bands.
    """
    canvas_obj.saveState()

    w, h = A4

    # Header bar
    canvas_obj.setFillColor(BRAND_NAVY)
    canvas_obj.rect(0, h - 1.1 * cm, w, 1.1 * cm, fill=1, stroke=0)
    canvas_obj.setFillColor(BRAND_WHITE)
    canvas_obj.setFont("Helvetica-Bold", 9)
    canvas_obj.drawString(MARGIN, h - 0.72 * cm, "URBANROOF  |  Detailed Diagnostic Report")
    canvas_obj.setFont("Helvetica", 8)
    canvas_obj.drawRightString(w - MARGIN, h - 0.72 * cm, datetime.now().strftime("%d %b %Y"))

    # Teal accent line under header
    canvas_obj.setFillColor(BRAND_TEAL)
    canvas_obj.rect(0, h - 1.2 * cm, w, 0.1 * cm, fill=1, stroke=0)

    # Footer
    canvas_obj.setFillColor(BRAND_LIGHT)
    canvas_obj.rect(0, 0, w, 0.9 * cm, fill=1, stroke=0)
    canvas_obj.setFillColor(BRAND_GREY)
    canvas_obj.setFont("Helvetica", 7)
    canvas_obj.drawCentredString(w / 2, 0.3 * cm,
        f"Page {doc.page}  |  Confidential — Urbanroof Property Inspection Services")

    canvas_obj.restoreState()


def _cover_on_page(canvas_obj, doc):
    """Page callback for the cover page — no header/footer chrome."""
    pass


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def build_pdf_report(
    ddr: dict,
    output_path: str,
    inspection_images: Optional[list[str]] = None,
    thermal_images: Optional[list[str]] = None,
) -> str:
    """
    Generate the full DDR PDF report and save it to output_path.

    Args:
        ddr:                Parsed DDR dict from ai_engine.generate_ddr().
        output_path:        File path where the PDF will be saved.
        inspection_images:  List of image paths from the inspection PDF.
        thermal_images:     List of image paths from the thermal PDF.

    Returns:
        The output_path string on success.

    Raises:
        Exception: propagated from ReportLab if PDF build fails.
    """
    inspection_images = inspection_images or []
    thermal_images    = thermal_images or []

    # Lookup dicts (filename -> full path) used by _area_findings to embed
    # each finding's image directly under it.
    inspection_lookup = {os.path.basename(p): p for p in inspection_images}
    thermal_lookup    = {os.path.basename(p): p for p in thermal_images}
    image_lookup       = {**inspection_lookup, **thermal_lookup}

    styles = _build_styles()
    story  = []

    # 1. Cover page
    _cover_page(story, ddr, styles)

    # 2. Property issue summary
    _property_issue_summary(story, ddr, styles)

    # 3. Area-wise observations (with images embedded per finding)
    used_filenames: set[str] = set()
    _area_findings(story, ddr, styles, image_lookup, inspection_lookup, thermal_lookup)
    for area in ddr.get("areas", []):
        for finding in area.get("findings", []):
            fname = finding.get("image_filename", "")
            if fname and fname != "Image Not Available":
                used_filenames.add(fname)

    # 4. Priority actions
    _priority_actions(story, ddr, styles)

    # 5. Additional notes
    _additional_notes(story, ddr, styles)

    # 6. Missing or unclear information
    _missing_information(story, ddr, styles)

    # 7. Leftover images the AI didn't attach to any finding (if any)
    leftover_images = [
        path for filename, path in image_lookup.items()
        if filename not in used_filenames
    ]
    if leftover_images:
        _image_gallery(story, leftover_images, styles)

    # 8. Conclusion
    _conclusion(story, ddr, styles)

    # Build the PDF
    doc = SimpleDocTemplate(
        output_path,
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=1.5 * cm,
        bottomMargin=1.2 * cm,
        title=ddr.get("report_title", "DDR Report"),
        author=ddr.get("prepared_by", "Urbanroof"),
    )

    doc.build(story, onFirstPage=_cover_on_page, onLaterPages=_on_page)

    logger.info("PDF report saved to: %s", output_path)
    return output_path