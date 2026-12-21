# OCRia-1.7 Doc Parser

A small web app for document parsing with [LlamaParse](https://www.llamaindex.ai/)'s **OCRia-1.7** models. Upload a document in the browser and get back clean markdown plus bounding-box grounding drawn over the original page renders.

Built following [Introducing OCRia 1.7](https://www.llamaindex.ai/blog/introducing-ocria-1-7): OCRia-1.7 improves chart understanding, complex table reconstruction, handwritten annotation reading, and visual grounding.

## Features

- **Two OCRia-1.7 tiers** (via the LlamaParse v2 API, `version: latest`):
  - `agentic` — OCRia-1.7-4B, best accuracy on complex documents (10 credits/page)
  - `cost_effective` — OCRia-1.7-2B, high-volume processing (3 credits/page)
- **Markdown output** per page, rendered in the browser.
- **Bounding-box grounding**: every detected element (headings, text, tables, images, ...) is drawn as a colored overlay on the rendered page. Click an item chip to highlight its boxes.
- **Local page renders** for PDFs (PyMuPDF) and images, so boxes line up with the source page.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Set your LlamaParse API key (from [cloud.llamaindex.ai](https://cloud.llamaindex.ai)):

```bash
export LLAMA_CLOUD_API_KEY=your_api_key_here
```

or copy `.env.example` to `.env` and fill it in.

Run:

```bash
python app.py
```

Open http://localhost:5000 (override the port with `PORT`).

## How it works

1. The browser uploads the file to `POST /api/parse` on the Flask backend.
2. The backend calls `POST https://api.cloud.llamaindex.ai/api/v2/parse/upload` with `configuration={"tier": <tier>, "version": "latest"}`, then polls `GET /api/v2/parse/{job_id}` until the job completes.
3. It fetches the result with `expand=markdown,items,usage` and normalizes the per-page markdown and layout items.
4. PDF pages are rendered to PNG with PyMuPDF (images are served as-is); other file types get markdown only.
5. The frontend overlays each item's `bbox` (`x`, `y`, `w`, `h` in page points, optional clockwise rotation `r`) on the page image using percentage coordinates derived from `page_width`/`page_height`.

## Notes

- Items without a local page render (e.g. DOCX, PPTX) still return parsed markdown and item data, just without the visual overlay.
- For pages with rotation, boxes may need the optional `r` rotation applied; the overlay passes it through as a CSS transform.
- API key stays on the server; the browser only talks to the Flask app.
