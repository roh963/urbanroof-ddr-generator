# Urbanroof DDR Generator

A professional AI-powered **Detailed Diagnostic Report (DDR)** generator for
property inspection companies. Upload an Inspection Report PDF and a Thermal
Report PDF; get a branded, structured PDF DDR back in under a minute — with
extracted images placed directly under the relevant finding.

This project was built for the Urbanroof **AI Generalist / Applied AI Builder**
assignment: *"Build an AI system that reads both documents and generates a
Main DDR (Detailed Diagnostic Report)."*

---

## Architecture

```
ddr-generator/
├── app.py              → Streamlit web UI (entry point)
├── extractor.py         → PDF text + image extraction (pdfplumber + PyMuPDF)
├── ai_engine.py         → LangChain + OpenAI integration (merges both reports into DDR JSON)
├── report_builder.py    → ReportLab PDF generation (places images under findings)
├── utils.py             → Shared helper functions
├── prompts.py           → All AI prompts + DDR JSON schema, stored centrally
├── requirements.txt     → Python dependencies
├── .env.example          → API key template
└── sample_outputs/       → Generated reports land here
```

**AI stack:** LangChain (`langchain-openai`) + the OpenAI API. The model is
configurable in `ai_engine.py` (`MODEL = "gpt-4o"` by default).

---

## Prerequisites

| Requirement | Version |
|-------------|---------|
| Python      | 3.10 or higher |
| pip         | 23+ recommended |
| OpenAI account | API access with billing enabled |

---

## Step-by-Step Setup

### 1. Clone / download the project

```bash
git clone <your-repo-url>
cd ddr-generator
```

Or simply unzip the project folder.

### 2. Create a virtual environment (recommended)

```bash
# macOS / Linux
python3 -m venv venv
source venv/bin/activate

# Windows (PowerShell)
python -m venv venv
.\venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

This installs:
- `langchain` / `langchain-openai` / `openai` — LLM orchestration + API client
- `streamlit` — web UI
- `pdfplumber` — PDF text + table extraction
- `PyMuPDF` — PDF image extraction (imported as `fitz`)
- `reportlab` — PDF report generation
- `python-dotenv` — `.env` file loading
- `Pillow` — image handling
- `pandas` — optional table utilities

### 4. Configure your API key

```bash
cp .env.example .env
```

Open `.env` and paste your OpenAI API key:

```
OPENAI_API_KEY=sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

Get a key at: https://platform.openai.com/api-keys

### 5. Run the app

```bash
streamlit run app.py
```

Your browser will open at **http://localhost:8501**

---

## Usage

1. **Upload** your Inspection Report PDF in the left panel.
2. **Upload** your Thermal Report PDF in the right panel.
3. Optionally expand **Advanced Options** to:
   - Toggle image extraction (default: on)
   - Adjust AI output token limit
   - Enable intermediate JSON saving
4. Click **🚀 Generate DDR Report**.
5. Watch the progress bar — AI analysis takes ~20–40 seconds.
6. Review the **preview** sections on screen.
7. Click **⬇️ Download DDR PDF Report**.

Generated reports are also saved in `sample_outputs/` with timestamps.

---

## DDR Output Structure

Per the assignment brief, every generated DDR follows this exact structure:

1. **Property Issue Summary** — short overview of the property's condition
2. **Area-wise Observations** — one section per area (Kitchen, Terrace, etc.),
   each containing the relevant findings with the **extracted image placed
   directly underneath it** (or `"Image Not Available"` if none exists)
3. **Probable Root Cause** — per finding, the AI's best-supported explanation
4. **Severity Assessment (with reasoning)** — severity label *plus* the
   reasoning behind it, not just a tag
5. **Recommended Actions** — actionable next step per finding, and a
   consolidated priority action table
6. **Additional Notes** — anything noteworthy that doesn't fit a specific
   finding (e.g. equipment used, areas not scanned)
7. **Missing or Unclear Information** — explicitly listed, each item marked
   `"Not Available"` rather than guessed at

**Hard rules enforced in the system prompt (`prompts.py`):**
- The AI must never invent facts not present in the source documents.
- If the two reports conflict, the conflict is stated explicitly rather than
  silently resolved.
- Missing data is always labelled `"Not Available"`, never left blank or
  fabricated.

---

## How Images Are Matched to Sections

1. `extractor.py` extracts every embedded image (and falls back to a
   full-page render when a page has no embedded image, e.g. thermal heat-map
   pages) and records the **page number** each image came from.
2. `ai_engine.py` includes a manifest of available image filenames (with
   their page numbers and source report) in the prompt sent to the model.
3. The model assigns the most relevant image filename to each finding using
   page-proximity context, or writes `"Image Not Available"` if nothing fits.
4. `report_builder.py` looks up that filename against the actual extracted
   image paths and embeds the image **directly under the finding it belongs
   to** — not in a generic end-of-report gallery.

---

## Configuration

| Environment Variable | Default | Description |
|---------------------|---------|--------------|
| `OPENAI_API_KEY`     | —       | **Required.** Your OpenAI API key |
| `OUTPUT_DIR`         | `sample_outputs` | Directory for saved reports |

---

## Troubleshooting

### "OPENAI_API_KEY not set"
- Make sure you copied `.env.example` to `.env` (not `.env.example`).
- Make sure the app was started *after* the `.env` file was created.

### "No text extracted from PDF"
- Some scanned PDFs contain only images, not machine-readable text.
- The system will still attempt to extract images and render pages.
- For scanned PDFs, consider adding OCR (pytesseract) as an extension.

### PDF report fails to open / is corrupt
- This is rare. Delete the file from `sample_outputs/` and try again.
- Check the terminal for ReportLab error messages.

### Images not appearing under a finding
- Check the saved intermediate JSON (enable "Save intermediate JSON" in
  Advanced Options) and confirm the finding has an `image_filename` value
  other than `"Image Not Available"`.
- If the filename the model chose doesn't match any extracted image, the
  report falls back to printing `"Image Not Available"` under that finding.

### Rate limit errors from OpenAI
- You have hit OpenAI's rate limit. Wait 60 seconds and try again.
- Consider upgrading your OpenAI usage tier for higher limits.

---

## Extending the Project

### Add a new section to the DDR
Edit `prompts.py` → `DDR_SYSTEM_PROMPT`. Add the new field to the JSON
schema. `report_builder.py` will need a matching render function if it's a
new top-level section.

### Change the report branding
Edit the colour constants at the top of `report_builder.py`:
```python
BRAND_NAVY  = colors.HexColor("#1A2E4A")
BRAND_TEAL  = colors.HexColor("#00A99D")
```

### Use a different OpenAI model
Change the `MODEL` constant in `ai_engine.py`:
```python
MODEL = "gpt-4.1"   # or any other available chat model
```

### Generalising to other report formats
The extractor and prompt are deliberately content-agnostic (no hardcoded
area names or finding text) so the same pipeline works on any inspection +
thermal report pair, not just the sample files used during development.

---

## File Output

Reports are saved as:
```
sample_outputs/DDR_Report_YYYYMMDD_HHMMSS.pdf
```

Optional JSON intermediate output:
```
sample_outputs/DDR_Data_YYYYMMDD_HHMMSS.json
```

---

## License

Proprietary — Urbanroof Property Inspection Services.