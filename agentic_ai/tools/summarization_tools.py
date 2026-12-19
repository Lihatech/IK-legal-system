"""
agentic_ai/tools/summarization_tools.py
───────────────────────────────────────
Tool adapter interfacing with Module 4:
Legal Summary Backend (Port 8003).
"""

import os
import json
import time
import requests
from pathlib import Path
from typing import Dict, Any, Optional
from agentic_ai.config import SUMMARY_URL, PROJECT_ROOT, HTTP_TIMEOUT


def get_summary_history() -> Dict[str, Any]:
    """Retrieve historical case summaries from Port 8003."""
    t0 = time.time()
    try:
        resp = requests.get(f"{SUMMARY_URL}/api/history", timeout=HTTP_TIMEOUT)
        data = resp.json() if resp.status_code == 200 else {"error": resp.text}
        return {
            "success": resp.status_code == 200,
            "data": data,
            "latency_ms": (time.time() - t0) * 1000
        }
    except Exception as e:
        return {"success": False, "error": str(e), "latency_ms": (time.time() - t0) * 1000}


def get_summary_details(summary_id: str) -> Dict[str, Any]:
    """Retrieve full details of a specific summary from Port 8003."""
    t0 = time.time()
    try:
        resp = requests.get(f"{SUMMARY_URL}/api/history/{summary_id}", timeout=HTTP_TIMEOUT)
        data = resp.json() if resp.status_code == 200 else {"error": resp.text}
        return {
            "success": resp.status_code == 200,
            "data": data,
            "latency_ms": (time.time() - t0) * 1000
        }
    except Exception as e:
        return {"success": False, "error": str(e), "latency_ms": (time.time() - t0) * 1000}


def summarize_pdf_document(
    file_path: str,
    summary_length: str = "medium",  # short, medium, long
    focus_areas: Optional[list] = None,
    language: str = "english",
    detailed: bool = False
) -> Dict[str, Any]:
    """Send a PDF file to Port 8003 for AI summarization."""
    t0 = time.time()
    p = Path(file_path)
    if not p.is_absolute():
        p = PROJECT_ROOT / file_path

    if not p.exists():
        return {"success": False, "error": f"PDF file not found: {file_path}", "latency_ms": (time.time() - t0) * 1000}

    endpoint = f"{SUMMARY_URL}/api/summarize/detailed" if detailed else f"{SUMMARY_URL}/api/summarize"

    prefs = {
        "summary_length": summary_length,
        "focus_area": focus_areas or ["Case Facts", "Issues", "Arguments", "Ruling"],
        "output_language": language
    }

    try:
        with open(p, "rb") as f:
            files = {"pdf_file": (p.name, f, "application/pdf")}
            data = {"preferences": json.dumps(prefs)}
            resp = requests.post(endpoint, files=files, data=data, timeout=HTTP_TIMEOUT * 2)

        result = resp.json() if resp.status_code == 200 else {"error": resp.text}
        return {
            "success": resp.status_code == 200,
            "data": result,
            "summary_type": "detailed" if detailed else "standard",
            "latency_ms": (time.time() - t0) * 1000
        }
    except Exception as e:
        return {"success": False, "error": str(e), "latency_ms": (time.time() - t0) * 1000}

