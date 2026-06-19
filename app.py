"""
app.py
------
Streamlit UI for the Urbanroof DDR Generator.

Run with:
    streamlit run app.py
"""

import os
import tempfile
import time
import json
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

# Load .env before importing project modules so API key is available
load_dotenv()

from extractor import extract_all
from ai_engine import generate_ddr, validate_ddr_structure
from report_builder import build_pdf_report
from utils import (
    configure_logging,
    generate_output_filename,
    get_output_path,
    ensure_dir,
    save_json,
)

# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------
configure_logging("INFO")
ensure_dir("sample_outputs")

st.set_page_config(
    page_title="Urbanroof DDR Generator",
    page_icon="🏠",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# Custom CSS
# ---------------------------------------------------------------------------
st.markdown("""
<style>
    /* Brand colours */
    :root {
        --brand-navy: #1A2E4A;
        --brand-teal: #00A99D;
    }

    /* Top header bar */
    .stApp header { background-color: var(--brand-navy) !important; }

    /* Sidebar */
    section[data-testid="stSidebar"] {
        background-color: #F4F7FB;
    }

    /* Upload boxes */
    .stFileUploader > div {
        border: 2px dashed var(--brand-teal) !important;
        border-radius: 8px;
    }

    /* Primary button */
    .stButton > button[kind="primary"] {
        background-color: var(--brand-teal);
        color: white;
        border-radius: 6px;
        font-weight: 600;
        padding: 0.5rem 1.5rem;
    }
    .stButton > button[kind="primary"]:hover {
        background-color: var(--brand-navy);
    }

    /* Card style */
    .info-card {
        background: #F4F7FB;
        border-left: 4px solid var(--brand-teal);
        padding: 0.8rem 1rem;
        border-radius: 4px;
        margin-bottom: 0.6rem;
    }
</style>
""", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Sidebar — branding + instructions
# ---------------------------------------------------------------------------
with st.sidebar:
    st.image(
        "https://via.placeholder.com/220x60/1A2E4A/FFFFFF?text=URBANROOF",
        use_container_width=True,
    )
    st.markdown("## DDR Generator")
    st.markdown(
        "Upload your **Inspection Report** and **Thermal Report** PDFs.\n\n"
        "The AI will merge and analyse both documents to produce a professional "
        "**Detailed Diagnostic Report (DDR)** PDF."
    )
    st.divider()
    st.markdown("**Steps:**")
    st.markdown("1. Upload both PDFs below")
    st.markdown("2. Click **Generate DDR**")
    st.markdown("3. Review the preview")
    st.markdown("4. Download your PDF")
    st.divider()
    st.caption("Powered by OpenAI (LangChain) · Urbanroof © 2024")


# ---------------------------------------------------------------------------
# Main page
# ---------------------------------------------------------------------------
st.title("🏠 Urbanroof — Detailed Diagnostic Report Generator")
st.markdown("Upload the two source PDFs and let AI build your DDR in seconds.")

col1, col2 = st.columns(2)

with col1:
    st.subheader("📋 Inspection Report")
    inspection_file = st.file_uploader(
        "Upload Inspection Report PDF",
        type=["pdf"],
        key="inspection",
        help="The general structural / condition inspection report.",
    )

with col2:
    st.subheader("🌡️ Thermal Report")
    thermal_file = st.file_uploader(
        "Upload Thermal Report PDF",
        type=["pdf"],
        key="thermal",
        help="The infrared / thermal imaging report.",
    )

st.divider()

# Advanced options (collapsed by default)
with st.expander("⚙️ Advanced Options", expanded=False):
    adv_col1, adv_col2 = st.columns(2)
    with adv_col1:
        extract_images = st.checkbox(
            "Extract & embed images in report",
            value=True,
            help="Extracts images from both PDFs and adds a gallery to the DDR.",
        )
        max_tokens = st.slider(
            "Max AI output tokens",
            min_value=1024,
            max_value=8192,
            value=4096,
            step=256,
            help="Higher = more detailed report, uses more API credits.",
        )
    with adv_col2:
        save_json_output = st.checkbox(
            "Save intermediate JSON",
            value=False,
            help="Saves the raw AI JSON alongside the PDF for debugging.",
        )

# ---------------------------------------------------------------------------
# Generate button
# ---------------------------------------------------------------------------
generate_btn = st.button(
    "🚀 Generate DDR Report",
    type="primary",
    disabled=(inspection_file is None and thermal_file is None),
    use_container_width=True,
)

if inspection_file is None and thermal_file is None:
    st.info("Please upload at least one PDF to enable report generation.")

# ---------------------------------------------------------------------------
# Generation pipeline
# ---------------------------------------------------------------------------
if generate_btn:
    if not os.getenv("OPENAI_API_KEY"):
        st.error(
            "❌ **OPENAI_API_KEY not set.**  \n"
            "Copy `.env.example` to `.env` and add your OpenAI API key, then restart."
        )
        st.stop()

    progress = st.progress(0, text="Starting…")
    status   = st.empty()

    # Temporary directory for this run's images
    with tempfile.TemporaryDirectory() as tmp_dir:

        # ── Step 1: Extract Inspection Report ──────────────────────────────
        inspection_text   = ""
        inspection_images = []
        progress.progress(10, text="Extracting Inspection Report…")

        if inspection_file:
            insp_path = os.path.join(tmp_dir, "inspection.pdf")
            with open(insp_path, "wb") as fh:
                fh.write(inspection_file.read())

            status.info("📄 Extracting text and images from Inspection Report…")
            insp_result = extract_all(
                insp_path,
                output_folder=os.path.join(tmp_dir, "insp_imgs"),
            )
            inspection_text = insp_result["text"]["full_text"]
            inspection_images = (
                [image["path"] for image in insp_result["images"]]
                if extract_images else []
            )

            if insp_result["errors"]:
                st.warning(f"Inspection PDF warning: {'; '.join(insp_result['errors'])}")
            else:
                st.success(
                    f"✅ Inspection Report: {insp_result['page_count']} pages, "
                    f"{len(inspection_images)} images extracted."
                )
        else:
            st.warning("⚠️ No Inspection Report uploaded — continuing with Thermal only.")

        # ── Step 2: Extract Thermal Report ─────────────────────────────────
        thermal_text   = ""
        thermal_images = []
        progress.progress(25, text="Extracting Thermal Report…")

        if thermal_file:
            therm_path = os.path.join(tmp_dir, "thermal.pdf")
            with open(therm_path, "wb") as fh:
                fh.write(thermal_file.read())

            status.info("🌡️ Extracting text and images from Thermal Report…")
            therm_result = extract_all(
                therm_path,
                output_folder=os.path.join(tmp_dir, "therm_imgs"),
            )
            thermal_text = therm_result["text"]["full_text"]
            thermal_images = (
                [image["path"] for image in therm_result["images"]]
                if extract_images else []
            )

            if therm_result["errors"]:
                st.warning(f"Thermal PDF warning: {'; '.join(therm_result['errors'])}")
            else:
                st.success(
                    f"✅ Thermal Report: {therm_result['page_count']} pages, "
                    f"{len(thermal_images)} images extracted."
                )
        else:
            st.warning("⚠️ No Thermal Report uploaded — continuing with Inspection only.")

        # ── Step 3: AI Analysis ────────────────────────────────────────────
        progress.progress(45, text="Sending to OpenAI for analysis…")
        status.info("🤖 OpenAI is analysing both reports — this may take 20–40 seconds…")

        t_start = time.time()
        ddr_data = generate_ddr(
            inspection_text=inspection_text,
            thermal_text=thermal_text,
            inspection_images=insp_result["images"] if inspection_file else [],
            thermal_images=therm_result["images"] if thermal_file else [],
            max_tokens=max_tokens,
        )
        elapsed = round(time.time() - t_start, 1)

        if "error" in ddr_data:
            st.error(f"❌ AI generation failed: {ddr_data['error']}")
            st.stop()

        is_valid, missing = validate_ddr_structure(ddr_data)
        if not is_valid:
            st.warning(f"⚠️ DDR structure incomplete — missing: {missing}. Report may be partial.")

        st.success(f"✅ AI analysis complete in {elapsed}s.")
        progress.progress(65, text="Building PDF…")

        # ── Step 4: Save JSON (optional) ───────────────────────────────────
        if save_json_output:
            json_name = generate_output_filename("DDR_Data", "json")
            json_path = get_output_path(json_name)
            save_json(ddr_data, json_path)
            st.caption(f"JSON saved to `{json_path}`")

        # ── Step 5: Build PDF ──────────────────────────────────────────────
        status.info("📄 Building professional PDF report…")
        pdf_name = generate_output_filename("DDR_Report", "pdf")
        pdf_path = get_output_path(pdf_name)

        try:
            build_pdf_report(
                ddr=ddr_data,
                output_path=pdf_path,
                inspection_images=inspection_images,
                thermal_images=thermal_images,
            )
        except Exception as exc:
            st.error(f"❌ PDF build failed: {exc}")
            st.stop()

        progress.progress(100, text="Done!")
        status.success(f"🎉 DDR Report generated: **{pdf_name}**")

        # ── Step 6: Preview + Download ─────────────────────────────────────
        st.divider()
        st.subheader("📊 Report Preview")

        # Show key fields
        preview_col1, preview_col2, preview_col3 = st.columns(3)
        with preview_col1:
            st.metric("Property", ddr_data.get("property_address", "N/A")[:30])
        with preview_col2:
            st.metric("Overall Condition", ddr_data.get("overall_condition_rating", "N/A"))
        with preview_col3:
            section_count = len(ddr_data.get("areas", []))
            action_count  = len(ddr_data.get("priority_action_items", []))
            st.metric("Areas / Actions", f"{section_count} / {action_count}")

        # Property issue summary
        with st.expander("Property Issue Summary", expanded=True):
            st.write(ddr_data.get("property_issue_summary", ""))

        # Areas accordion
        with st.expander("📋 Area-wise Observations"):
            for area in ddr_data.get("areas", []):
                st.markdown(f"**{area.get('area_name', 'Area')}**")
                for f in area.get("findings", []):
                    sev = f.get("severity", "")
                    col_a, col_b = st.columns([1, 4])
                    with col_a:
                        _sev_colour = {
                            "critical": "🔴", "high": "🟠",
                            "moderate": "🟡", "low": "🟢",
                        }.get(sev.lower(), "⚪")
                        st.markdown(f"{_sev_colour} **{sev}**")
                    with col_b:
                        st.markdown(f"**{f.get('item','')}** — {f.get('description','')}")
                        st.caption(
                            f"Root cause: {f.get('probable_root_cause', 'Not Available')}  \n"
                            f"Why this severity: {f.get('severity_reasoning', 'Not Available')}  \n"
                            f"Recommended action: {f.get('recommended_action', 'Not Available')}"
                        )
                        if f.get("conflict_note"):
                            st.warning(f"⚠️ Conflict: {f['conflict_note']}")
                st.divider()

        # Priority actions table
        with st.expander("⚠️ Priority Action Items"):
            actions = ddr_data.get("priority_action_items", [])
            if actions:
                st.table(actions)
            else:
                st.info("No priority actions listed.")

        # Additional notes
        with st.expander("📝 Additional Notes"):
            notes = ddr_data.get("additional_notes", [])
            if notes:
                for n in notes:
                    st.markdown(f"- {n}")
            else:
                st.info("None noted.")

        # Missing or unclear information
        with st.expander("❓ Missing or Unclear Information"):
            missing = ddr_data.get("missing_or_unclear_information", [])
            if missing:
                for m in missing:
                    st.markdown(f"- {m}")
            else:
                st.info("No missing or unclear information identified.")

        # Download button
        st.divider()
        with open(pdf_path, "rb") as pdf_fh:
            st.download_button(
                label="⬇️ Download DDR PDF Report",
                data=pdf_fh.read(),
                file_name=pdf_name,
                mime="application/pdf",
                type="primary",
                use_container_width=True,
            )
        st.caption(f"Report also saved to `{pdf_path}`")