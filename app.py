import json
import os
import tempfile
import time
from pathlib import Path

import pymupdf
import requests
from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request, send_from_directory

ENV_FILES = list(dict.fromkeys([Path(__file__).resolve().parent / ".env", Path.cwd() / ".env"]))
for env_file in ENV_FILES:
    if env_file.is_file():
        load_dotenv(env_file)

API_BASE = os.environ.get("LLAMA_API_BASE", "https://api.cloud.llamaindex.ai").rstrip("/")
API_KEY = os.environ.get("LLAMA_CLOUD_API_KEY") or os.environ.get("LLAMA_PARSE_API_KEY")
TIERS = ("agentic", "cost_effective")
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
POLL_INTERVAL_SECONDS = 2
POLL_TIMEOUT_SECONDS = 600
RENDER_DIR = Path(tempfile.gettempdir()) / "ocria-doc-parser-renders"
RENDER_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024
app.logger.info("LlamaParse API key: %s", "configured" if API_KEY else "NOT configured (set LLAMA_CLOUD_API_KEY)")


class ParseError(Exception):
    pass


def auth_headers():
    return {"Authorization": f"Bearer {API_KEY}"}


def wait_for_job(job_id):
    deadline = time.time() + POLL_TIMEOUT_SECONDS
    while True:
        response = requests.get(f"{API_BASE}/api/v2/parse/{job_id}", headers=auth_headers(), timeout=60)
        response.raise_for_status()
        job = response.json().get("job") or {}
        status = job.get("status")
        if status in ("COMPLETED", "FAILED", "CANCELLED"):
            return job
        if time.time() > deadline:
            raise ParseError(f"Timed out waiting for parse job {job_id}")
        time.sleep(POLL_INTERVAL_SECONDS)


def parse_document(file_bytes, filename, tier):
    try:
        upload = requests.post(
            f"{API_BASE}/api/v2/parse/upload",
            headers=auth_headers(),
            files={"file": (filename, file_bytes)},
            data={"configuration": json.dumps({"tier": tier, "version": "latest"})},
            timeout=120,
        )
        upload.raise_for_status()
    except requests.HTTPError as exc:
        detail = exc.response.text if exc.response is not None else str(exc)
        hint = ""
        if "invalid api key" in detail.lower() or "region" in detail.lower():
            hint = (
                " Your key may belong to a different region: North America keys use "
                "https://api.cloud.llamaindex.ai, Europe keys use https://api.cloud.eu.llamaindex.ai "
                "(set LLAMA_API_BASE in .env to match the region of your cloud.llamaindex.ai account)."
            )
        raise ParseError(f"LlamaParse upload failed: {detail}{hint}") from exc
    job_id = upload.json()["id"]
    job = wait_for_job(job_id)
    if job.get("status") != "COMPLETED":
        raise ParseError(f"Parse job {job_id} {job.get('status')}: {job.get('error_message') or 'unknown error'}")
    result = requests.get(
        f"{API_BASE}/api/v2/parse/{job_id}",
        headers=auth_headers(),
        params={"expand": "markdown,items,usage"},
        timeout=60,
    )
    result.raise_for_status()
    return result.json()


def render_pages(file_bytes, filename, job_id):
    images = {}
    suffix = Path(filename or "").suffix.lower()
    if suffix == ".pdf":
        with pymupdf.open(stream=file_bytes, filetype="pdf") as doc:
            for index in range(doc.page_count):
                name = f"{job_id}_p{index + 1}.png"
                pix = doc[index].get_pixmap(matrix=pymupdf.Matrix(2, 2))
                pix.save(str(RENDER_DIR / name))
                images[index + 1] = f"/renders/{name}"
    elif suffix in IMAGE_SUFFIXES:
        name = f"{job_id}_p1{suffix}"
        (RENDER_DIR / name).write_bytes(file_bytes)
        images[1] = f"/renders/{name}"
    return images


def normalize_result(data, images):
    markdown_pages = {p["page_number"]: p for p in (data.get("markdown") or {}).get("pages", [])}
    item_pages = {p["page_number"]: p for p in (data.get("items") or {}).get("pages", [])}
    pages = []
    for page_number in sorted(set(markdown_pages) | set(item_pages)):
        markdown_page = markdown_pages.get(page_number, {})
        item_page = item_pages.get(page_number, {})
        items = []
        for item in item_page.get("items") or []:
            boxes = [
                {"x": b["x"], "y": b["y"], "w": b["w"], "h": b["h"], "r": b.get("r", 0)}
                for b in (item.get("bbox") or [])
            ]
            items.append({"type": item.get("type") or "text", "md": item.get("md") or "", "boxes": boxes})
        pages.append(
            {
                "page_number": page_number,
                "width": item_page.get("page_width"),
                "height": item_page.get("page_height"),
                "markdown": markdown_page.get("markdown") or "",
                "image_url": images.get(page_number),
                "items": items,
            }
        )
    job = data.get("job") or {}
    return {
        "job_id": job.get("id"),
        "tier": job.get("tier"),
        "credits": (job.get("usage") or {}).get("credits"),
        "pages": pages,
    }


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/status")
def status():
    return jsonify(
        api_key_configured=bool(API_KEY),
        api_base=API_BASE,
        env_files_found=[str(path) for path in ENV_FILES if path.is_file()],
    )


@app.post("/api/parse")
def parse():
    if not API_KEY:
        checked = ", ".join(str(path) for path in ENV_FILES)
        return jsonify(error=(
            "Missing API key. Set the LLAMA_CLOUD_API_KEY environment variable, or create a file named "
            f"exactly '.env' (not '.env.txt') next to app.py containing 'LLAMA_CLOUD_API_KEY=your_key', "
            f"then restart the server. Checked locations: {checked}."
        )), 500
    file = request.files.get("file")
    if file is None or not file.filename:
        return jsonify(error="No file uploaded."), 400
    tier = request.form.get("tier", "agentic")
    if tier not in TIERS:
        return jsonify(error=f"Invalid tier {tier!r}. Choose one of: {', '.join(TIERS)}"), 400
    file_bytes = file.read()
    try:
        data = parse_document(file_bytes, file.filename, tier)
        images = render_pages(file_bytes, file.filename, data["job"]["id"])
    except ParseError as exc:
        return jsonify(error=str(exc)), 502
    except requests.RequestException as exc:
        return jsonify(error=f"Could not complete the LlamaParse request: {exc}"), 502
    return jsonify(normalize_result(data, images))


@app.get("/renders/<path:name>")
def rendered_page(name):
    return send_from_directory(RENDER_DIR, name)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "5000")))
