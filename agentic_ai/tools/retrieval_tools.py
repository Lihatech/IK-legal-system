"""
agentic_ai/tools/retrieval_tools.py
───────────────────────────────────
Tool adapter interfacing with Module 5:
Document Retrieval & Indian Kanoon MCP (Port 8004).
"""

import os
import time
import requests
from pathlib import Path
from typing import Dict, Any, List, Optional
from agentic_ai.config import DOC_RETRIEVAL_URL, PROJECT_ROOT, HTTP_TIMEOUT


def get_downloaded_judgments() -> Dict[str, Any]:
    """Scan and list all judgments downloaded in the local repository."""
    t0 = time.time()
    downloads_root = PROJECT_ROOT / "indiankanoon-mcp" / "ui" / "downloads"
    judgments = []
    
    if downloads_root.exists():
        for root, _, files in os.walk(downloads_root):
            for f in files:
                if f.lower().endswith((".pdf", ".html", ".txt")):
                    full_p = Path(root) / f
                    rel_p = full_p.relative_to(downloads_root)
                    judgments.append({
                        "filename": f,
                        "relative_path": str(rel_p),
                        "full_path": str(full_p),
                        "size_bytes": full_p.stat().st_size,
                        "extension": full_p.suffix.lower()
                    })
                    
    latency = (time.time() - t0) * 1000
    return {
        "success": True,
        "count": len(judgments),
        "files": judgments[:50],  # Return up to 50 most recent
        "latency_ms": latency
    }


def download_kanoon_batch(year: int, month: str, court: str = "Supreme Court of India", max_count: int = 5, use_pdf: bool = True) -> Dict[str, Any]:
    """Trigger a batch download job from Indian Kanoon on Port 8004."""
    t0 = time.time()
    try:
        payload = {
            "year": year,
            "month": month,
            "court": court,
            "max_count": max_count,
            "use_pdf": use_pdf
        }
        resp = requests.post(f"{DOC_RETRIEVAL_URL}/api/download", json=payload, timeout=HTTP_TIMEOUT)
        data = resp.json() if resp.status_code in (200, 201) else {"error": resp.text}
        return {
            "success": resp.status_code in (200, 201),
            "data": data,
            "latency_ms": (time.time() - t0) * 1000
        }
    except Exception as e:
        return {"success": False, "error": str(e), "latency_ms": (time.time() - t0) * 1000}


def read_judgment_text(file_path: str, max_chars: int = 8000) -> Dict[str, Any]:
    """Extract and read plain text from a stored judgment file for downstream agents."""
    t0 = time.time()
    p = Path(file_path)
    if not p.is_absolute():
        p = PROJECT_ROOT / file_path

    if not p.exists():
        return {"success": False, "error": f"File not found: {file_path}", "latency_ms": (time.time() - t0) * 1000}

    try:
        text = ""
        if p.suffix.lower() == ".pdf":
            try:
                import pypdf
                reader = pypdf.PdfReader(str(p))
                for page in reader.pages[:15]:
                    t = page.extract_text()
                    if t:
                        text += t + "\n"
            except Exception:
                try:
                    import PyPDF2
                    reader = PyPDF2.PdfReader(str(p))
                    for page in reader.pages[:15]:
                        t = page.extract_text()
                        if t:
                            text += t + "\n"
                except Exception as pe:
                    return {"success": False, "error": f"PDF extraction failed: {pe}"}
        else:
            with open(p, "r", encoding="utf-8", errors="ignore") as f:
                text = f.read()

        truncated = len(text) > max_chars
        content = text[:max_chars]

        return {
            "success": True,
            "filename": p.name,
            "content": content,
            "total_length": len(text),
            "truncated": truncated,
            "latency_ms": (time.time() - t0) * 1000
        }
    except Exception as e:
        return {"success": False, "error": str(e), "latency_ms": (time.time() - t0) * 1000}

