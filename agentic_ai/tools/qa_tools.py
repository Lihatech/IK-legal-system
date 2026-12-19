"""
agentic_ai/tools/qa_tools.py
────────────────────────────
Tool adapter interfacing with Module 3:
Legal Question Answering Backend (Port 8002).
"""

import time
import requests
from typing import Dict, Any, Optional
from agentic_ai.config import LEGAL_QA_URL, HTTP_TIMEOUT


def query_legal_qa(question: str, court: str = "all", language: str = "en") -> Dict[str, Any]:
    """Submit a question to the RAG-powered Legal QA Backend (Port 8002)."""
    t0 = time.time()
    try:
        payload = {
            "question": question,
            "court": court,
            "language": language
        }
        resp = requests.post(f"{LEGAL_QA_URL}/api/ask", json=payload, timeout=HTTP_TIMEOUT)
        data = resp.json() if resp.status_code == 200 else {"error": resp.text}
        return {
            "success": resp.status_code == 200,
            "data": data,
            "question": question,
            "latency_ms": (time.time() - t0) * 1000
        }
    except Exception as e:
        return {"success": False, "error": str(e), "latency_ms": (time.time() - t0) * 1000}


def get_qa_stats() -> Dict[str, Any]:
    """Retrieve knowledge base metrics from Port 8002."""
    t0 = time.time()
    try:
        resp = requests.get(f"{LEGAL_QA_URL}/api/stats", timeout=HTTP_TIMEOUT)
        data = resp.json() if resp.status_code == 200 else {"error": resp.text}
        return {
            "success": resp.status_code == 200,
            "data": data,
            "latency_ms": (time.time() - t0) * 1000
        }
    except Exception as e:
        return {"success": False, "error": str(e), "latency_ms": (time.time() - t0) * 1000}


def get_qa_history() -> Dict[str, Any]:
    """Retrieve recent Q&A interactions and answers from Port 8002."""
    t0 = time.time()
    try:
        resp = requests.get(f"{LEGAL_QA_URL}/api/history", timeout=HTTP_TIMEOUT)
        data = resp.json() if resp.status_code == 200 else {"error": resp.text}
        return {
            "success": resp.status_code == 200,
            "data": data,
            "latency_ms": (time.time() - t0) * 1000
        }
    except Exception as e:
        return {"success": False, "error": str(e), "latency_ms": (time.time() - t0) * 1000}


def submit_answer_review(qa_id: str, approved: bool, notes: str = "") -> Dict[str, Any]:
    """Submit judicial review/approval for a Legal QA answer."""
    t0 = time.time()
    try:
        payload = {"qa_id": qa_id, "approved": approved, "notes": notes}
        resp = requests.post(f"{LEGAL_QA_URL}/api/approve-answer", json=payload, timeout=HTTP_TIMEOUT)
        data = resp.json() if resp.status_code == 200 else {"error": resp.text}
        return {
            "success": resp.status_code == 200,
            "data": data,
            "latency_ms": (time.time() - t0) * 1000
        }
    except Exception as e:
        return {"success": False, "error": str(e), "latency_ms": (time.time() - t0) * 1000}


def trigger_kb_indexing(file_path: str, doc_id: str, title: str, court: str = "Supreme Court", year: int = 2024, month: str = "January") -> Dict[str, Any]:
    """Send a downloaded judgment to the Legal QA Backend for chunking & FAISS indexing."""
    t0 = time.time()
    try:
        payload = {
            "file_path": file_path,
            "doc_id": doc_id,
            "title": title,
            "court": court,
            "year": year,
            "month": month
        }
        resp = requests.post(f"{LEGAL_QA_URL}/api/index-judgment", json=payload, timeout=HTTP_TIMEOUT)
        data = resp.json() if resp.status_code == 200 else {"error": resp.text}
        return {
            "success": resp.status_code == 200,
            "data": data,
            "latency_ms": (time.time() - t0) * 1000
        }
    except Exception as e:
        return {"success": False, "error": str(e), "latency_ms": (time.time() - t0) * 1000}

