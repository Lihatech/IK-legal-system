"""
app.py — Flask Web UI Backend & MCP Client
Acts as the bridge between the browser UI and the MCP Server.

Run: python app.py
Open: http://localhost:5000
"""

import os
import sys
import json
import time
import uuid
import queue
import logging
import threading
from pathlib import Path
from datetime import datetime

from logger_setup import get_logger
logger = get_logger(__name__)

from flask import Flask, render_template, request, jsonify, Response, send_file
from flask_cors import CORS

# Add MCP server path
BASE_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(BASE_DIR.parent / 'evaluation'))
from capture import record as _eval_record


def _record_acquisition(task_id, task):
    files = task.get('files', [])
    errors = task.get('errors', [])
    known_parse = [f for f in files if f.get('index_status') in ('INDEXED', 'FAILED_NO_TEXT')]
    counters = {'downloaded': len(files), 'attempted': len(files)+len(errors), 'expected': task.get('total', 0),
                'cached': sum(bool(f.get('skipped')) for f in files),
                'metadata_present': sum(bool(f.get(key)) for f in files for key in ('id','title','court','date')),
                'metadata_expected': len(files)*4}
    if known_parse:
        counters.update(parsed=sum(f.get('index_status') == 'INDEXED' for f in known_parse), parse_attempts=len(known_parse))
    known_index = [f for f in files if f.get('index_status') in ('INDEXED', 'SKIPPED_DUPLICATE', 'FAILED_ERROR', 'FAILED_NO_TEXT', 'INDEX_FAILED_QA_UNREACHABLE')]
    if known_index:
        counters.update(indexed=sum(f.get('index_status') in ('INDEXED', 'SKIPPED_DUPLICATE') for f in known_index), index_attempts=len(known_index))
    _eval_record('document_retrieval', {'id': task_id, 'user_input': f'Download batch {task_id}', 'acquisition': counters})
MCP_SERVER_DIR = BASE_DIR / "mcp_server"
DOWNLOADS_DIR = BASE_DIR / "downloads"
sys.path.insert(0, str(MCP_SERVER_DIR))

# Import scraper directly (same logic the MCP server uses)
from scraper import (
    fetch_all_judgements,
    download_judgement,
    fetch_judgement_count,
    COURT_TYPES,
    MONTH_MAP,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

import requests
from dotenv import load_dotenv

load_dotenv()

# QA Backend URL (default: http://localhost:8002/api)
QA_API_URL = os.getenv("QA_API_URL", "http://localhost:8002/api").rstrip("/")

def send_to_qa_indexer(file_path: str, doc_id: str, title: str, court: str, year: int, month: str) -> dict:
    """
    Send a downloaded judgment PDF to Legal QA Backend (port 8002) for plain-text indexing.
    This runs in a background thread so it never blocks download completion.

    Do not retry a read timeout: the QA server may still be processing the first
    request, and retrying can create duplicate expensive indexing jobs.
    """
    endpoint = f"{QA_API_URL}/index-judgment"
    try:
        with open(file_path, "rb") as f:
            files = {"file": (os.path.basename(file_path), f, "application/pdf")}
            data = {
                "doc_id": str(doc_id),
                "case_name": title,
                "court": court,
                "year": str(year),
                "month": str(month),
                "source_path": file_path
            }
            resp = requests.post(endpoint, files=files, data=data, timeout=(10, 900))
            try:
                return resp.json()
            except Exception:
                return {"status": "FAILED_ERROR", "reason": resp.text[:200]}
    except requests.Timeout:
        logger.error(f"QA indexing timed out for doc {doc_id}")
        return {
            "status": "INDEXING_TIMEOUT",
            "doc_id": str(doc_id),
            "chunks_added": 0,
            "reason": "Legal QA indexing exceeded 15 minutes."
        }
    except requests.ConnectionError as net_err:
        logger.error(f"QA backend unreachable for doc {doc_id}: {net_err}")
        return {
            "status": "INDEX_FAILED_QA_UNREACHABLE",
            "doc_id": str(doc_id),
            "chunks_added": 0,
            "reason": "Legal QA backend unreachable on port 8002."
        }
    except Exception as exc:
        logger.error(f"Unexpected error while calling QA indexer for doc {doc_id}: {exc}", exc_info=True)
        return {
            "status": "FAILED_ERROR",
            "doc_id": str(doc_id),
            "chunks_added": 0,
            "reason": str(exc)
        }

app = Flask(__name__)
CORS(app)

# Track active download tasks: task_id → {"status", "progress", "total", "files", "errors", "done"}
download_tasks: dict[str, dict] = {}
task_events: dict[str, queue.Queue] = {}  # SSE event queues


def resolve_download_path(relative_path: str) -> Path:
    """Resolve a client-supplied download path without allowing directory traversal."""
    root = DOWNLOADS_DIR.resolve()
    candidate = (root / relative_path).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError("Invalid download path") from exc
    return candidate


# ───────────────────────────────────────────
# Helper: push SSE event to a task's queue
# ───────────────────────────────────────────
def push_event(task_id: str, event_type: str, data: dict):
    if task_id in task_events:
        payload = json.dumps({"type": event_type, **data})
        task_events[task_id].put(payload)


def index_pdf_in_background(
    task_id: str,
    file_entry: dict,
    file_path: str,
    doc_id: str,
    title: str,
    court: str,
    year: int,
    month: str,
):
    """Index a downloaded PDF without holding the download UI open."""
    logger.info(f"📤 Background indexing started: {os.path.basename(file_path)}")
    result = send_to_qa_indexer(file_path, doc_id, title, court, year, month)
    file_entry["index_status"] = result.get("status", "FAILED_ERROR")
    file_entry["index_details"] = result

    task = download_tasks.get(task_id)
    if task is not None:
        task["indexing_pending"] = max(0, task.get("indexing_pending", 1) - 1)
        if task.get('files') is not None:
            _record_acquisition(task_id, task)

    logger.info(
        f"Background indexing finished for doc {doc_id}: {file_entry['index_status']}"
    )
    push_event(task_id, "index_update", file_entry)


# ───────────────────────────────────────────
# Background download worker
# ───────────────────────────────────────────
def download_worker(task_id: str, year: int, month: str, court: str, max_count: int, use_pdf: bool):
    task = download_tasks[task_id]
    task["status"] = "running"

    court_name = court if court else "All_Courts"
    save_dir = str(DOWNLOADS_DIR / court_name / str(year) / month)
    os.makedirs(save_dir, exist_ok=True)

    push_event(task_id, "start", {"message": f"Searching for {month} {year} judgements..."})

    try:
        # Step 1: Fetch judgement list
        judgements = fetch_all_judgements(
            year=year,
            month_name=month,
            court=court,
            max_count=max_count,
            delay_seconds=1.2,
            progress_callback=lambda fetched, total: push_event(
                task_id, "search_progress",
                {"fetched": fetched, "total": total, "message": f"Found {fetched} / {total} judgements..."}
            ),
            save_dir=save_dir,
        )

        total = len(judgements)
        task["total"] = total
        push_event(task_id, "search_done", {
            "total": total,
            "message": f"Found {total} judgements. Starting downloads...",
        })

        downloaded_files = []
        errors = []

        # Step 2: Download each judgement
        for i, j in enumerate(judgements):
            if task.get("cancelled"):
                push_event(task_id, "cancelled", {"message": "Download cancelled by user."})
                break

            push_event(task_id, "download_progress", {
                "current": i + 1,
                "total": total,
                "title": j["title"][:80],
                "percentage": round(((i + 1) / total) * 100),
            })

            result = download_judgement(
                doc_id=j["id"],
                title=j["title"],
                output_dir=save_dir,
                use_pdf=use_pdf,
                delay_seconds=1.0,
            )

            if result["success"]:
                file_path = result["path"]
                is_pdf = file_path.endswith(".pdf")
                is_file_cached = result.get("skipped", False)

                index_status = "NOT_INDEXED_HTML" if not is_pdf else "PENDING"
                index_details = {}

                # Only newly downloaded PDF files go into the knowledge base. Indexing
                # is deliberately asynchronous so a slow embedding model cannot leave
                # the download UI sitting at 100% for several minutes.
                if is_pdf and not is_file_cached:
                    index_status = "INDEXING"
                    index_details = {"reason": "Indexing continues in the background."}
                elif is_pdf and is_file_cached:
                    index_status = "SKIPPED_EXISTING_DOWNLOAD"
                    index_details = {"reason": "File was already in downloads folder; only newly downloaded files are indexed."}
                else:
                    index_status = "NOT_INDEXED_HTML"
                    index_details = {"reason": "HTML downloads are not added to the knowledge base. Choose PDF to index."}

                file_entry = {
                    "id": j["id"],
                    "title": j["title"],
                    "court": j["court"],
                    "date": j["date"],
                    "path": result["path"],
                    "filename": os.path.basename(result["path"]),
                    "skipped": is_file_cached,
                    "file_type": "PDF" if is_pdf else "HTML",
                    "index_status": index_status,
                    "index_details": index_details,
                }
                downloaded_files.append(file_entry)
                push_event(task_id, "file_done", file_entry)

                if is_pdf and not is_file_cached:
                    task["indexing_pending"] = task.get("indexing_pending", 0) + 1
                    threading.Thread(
                        target=index_pdf_in_background,
                        args=(
                            task_id, file_entry, file_path, j["id"], j["title"],
                            j.get("court", court_name), year, month,
                        ),
                        daemon=True,
                    ).start()
            else:
                err = {"id": j["id"], "title": j["title"], "error": result.get("error", "Unknown")}
                errors.append(err)
                push_event(task_id, "file_error", err)

        # Compute summary metrics for UI
        indexed_count = sum(1 for f in downloaded_files if f.get("index_status") == "INDEXED")
        skipped_kb_count = sum(1 for f in downloaded_files if f.get("index_status") == "SKIPPED_DUPLICATE")
        failed_kb_count = sum(1 for f in downloaded_files if f.get("index_status") in ("FAILED_ERROR", "FAILED_NO_TEXT", "INDEX_FAILED_QA_UNREACHABLE"))
        html_not_indexed_count = sum(1 for f in downloaded_files if f.get("index_status") == "NOT_INDEXED_HTML")
        indexing_pending_count = sum(1 for f in downloaded_files if f.get("index_status") == "INDEXING")

        # Done!
        task["status"] = "done"
        task["files"] = downloaded_files
        task["errors"] = errors
        _record_acquisition(task_id, task)
        task["summary"] = {
            "downloaded": len(downloaded_files),
            "indexed": indexed_count,
            "skipped_kb": skipped_kb_count,
            "failed_kb": failed_kb_count,
            "indexing_pending": indexing_pending_count,
            "not_indexed_html": html_not_indexed_count,
            "failed_download": len(errors)
        }

        push_event(task_id, "done", {
            "downloaded": len(downloaded_files),
            "failed": len(errors),
            "indexed": indexed_count,
            "skipped_kb": skipped_kb_count,
            "failed_kb": failed_kb_count,
            "indexing_pending": indexing_pending_count,
            "not_indexed_html": html_not_indexed_count,
            "save_dir": save_dir,
            "message": f"✅ Downloads complete. {indexing_pending_count} PDF(s) continue indexing in the background.",
        })

    except Exception as e:
        logger.error(f"Download worker error: {e}", exc_info=True)
        task["status"] = "error"
        push_event(task_id, "error", {"message": str(e)})
    finally:
        task["done"] = True


# ───────────────────────────────────────────
# Routes
# ───────────────────────────────────────────
@app.route("/")
def index():
    return render_template(
        "index.html",
        courts=list(COURT_TYPES.keys()),
        months=list(MONTH_MAP.keys()),
        downloads_dir=str(DOWNLOADS_DIR),
    )


@app.route("/api/download", methods=["POST"])
def start_download():
    data = request.get_json()
    year = int(data.get("year", 2025))
    month = data.get("month", "January")
    court = data.get("court", "All Courts")
    max_count = int(data.get("max_count", 50))
    use_pdf = data.get("use_pdf", True)

    if month not in MONTH_MAP:
        return jsonify({"error": "Invalid month"}), 400

    # Requirement 1: Disallow starting a second download task while one is already running
    for tid, t in download_tasks.items():
        if t.get("status") in ("running", "queued") and not t.get("done") and not t.get("cancelled"):
            return jsonify({
                "error": "A download task is already in progress. Please wait for it to complete or cancel it before starting a new one."
            }), 409

    task_id = str(uuid.uuid4())
    download_tasks[task_id] = {
        "task_id": task_id,
        "year": year,
        "month": month,
        "court": court,
        "max_count": max_count,
        "status": "queued",
        "progress": 0,
        "total": 0,
        "files": [],
        "errors": [],
        "done": False,
        "created_at": datetime.now().isoformat(),
    }
    task_events[task_id] = queue.Queue()

    thread = threading.Thread(
        target=download_worker,
        args=(task_id, year, month, court, max_count, use_pdf),
        daemon=True,
    )
    thread.start()

    return jsonify({"task_id": task_id})


@app.route("/api/count", methods=["POST"])
def get_count():
    data = request.get_json()
    year = int(data.get("year", 2025))
    month = data.get("month", "January")
    court = data.get("court", "All Courts")

    if month not in MONTH_MAP:
        return jsonify({"error": "Invalid month"}), 400

    try:
        count = fetch_judgement_count(year, month, court)
        return jsonify({"count": count})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/stream/<task_id>")
def stream_events(task_id):
    """Server-Sent Events endpoint for real-time progress updates."""
    if task_id not in task_events:
        return jsonify({"error": "Task not found"}), 404

    def generate():
        q = task_events[task_id]
        while True:
            try:
                data = q.get(timeout=30)
                yield f"data: {data}\n\n"
                parsed = json.loads(data)
                if parsed.get("type") in ("done", "error", "cancelled"):
                    break
            except queue.Empty:
                # Send keepalive ping
                yield ": keepalive\n\n"

    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.route("/api/cancel/<task_id>", methods=["POST"])
def cancel_task(task_id):
    if task_id in download_tasks:
        download_tasks[task_id]["cancelled"] = True
        return jsonify({"status": "cancelling"})
    return jsonify({"error": "Task not found"}), 404


@app.route("/api/status/<task_id>")
def task_status(task_id):
    if task_id not in download_tasks:
        return jsonify({"error": "Task not found"}), 404
    task = download_tasks[task_id].copy()
    return jsonify(task)


@app.route("/api/open_folder", methods=["POST"])
def open_folder():
    data = request.get_json()
    folder = data.get("path", str(DOWNLOADS_DIR))
    try:
        os.startfile(folder)
        return jsonify({"status": "opened"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/history")
def download_history():
    """Return persistent retrieval history derived from downloaded files on disk."""
    DOWNLOADS_DIR.mkdir(exist_ok=True)
    records = []
    for file_path in DOWNLOADS_DIR.rglob("*"):
        if not file_path.is_file() or file_path.suffix.lower() not in {".pdf", ".html", ".htm"}:
            continue
        stat = file_path.stat()
        relative = file_path.relative_to(DOWNLOADS_DIR)
        parts = relative.parts
        records.append({
            "path": relative.as_posix(),
            "filename": file_path.name,
            "title": file_path.stem.replace("_", " "),
            "file_type": "PDF" if file_path.suffix.lower() == ".pdf" else "HTML",
            "court": parts[0].replace("_", " ") if len(parts) > 1 else "Unknown court",
            "year": parts[1] if len(parts) > 2 else "",
            "month": parts[2] if len(parts) > 3 else "",
            "size": stat.st_size,
            "retrieved_at": datetime.fromtimestamp(stat.st_mtime).isoformat(),
        })
    records.sort(key=lambda item: item["retrieved_at"], reverse=True)
    return jsonify({"history": records[:500], "total": len(records)})


@app.route("/api/history/file")
def history_file():
    try:
        file_path = resolve_download_path(request.args.get("path", ""))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if not file_path.is_file():
        return jsonify({"error": "File not found"}), 404
    return send_file(file_path, as_attachment=request.args.get("download") == "1")


@app.route("/api/history", methods=["DELETE"])
def delete_history_file():
    data = request.get_json(silent=True) or {}
    try:
        file_path = resolve_download_path(data.get("path", ""))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if not file_path.is_file():
        return jsonify({"error": "File not found"}), 404
    file_path.unlink()
    return jsonify({"status": "deleted"})


if __name__ == "__main__":
    DOWNLOADS_DIR.mkdir(exist_ok=True)
    logger.info("=" * 60)
    logger.info("  Indian Kanoon Judgement Downloader")
    logger.info("  Open: http://localhost:8004")
    logger.info("=" * 60)
    app.run(host="0.0.0.0", port=8004, debug=False, threaded=True)
