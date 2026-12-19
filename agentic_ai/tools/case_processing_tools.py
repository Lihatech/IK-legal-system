"""
agentic_ai/tools/case_processing_tools.py
──────────────────────────────────────────
Tool adapter interfacing with:
- Module 1: Main Case Processing Backend (Port 8000)
- Module 2: Case Research & Document Reference Backend (Port 8001)
"""

import time
import requests
from typing import Dict, Any, List, Optional
from agentic_ai.config import MAIN_BACKEND_URL, RESEARCH_BACKEND_URL, HTTP_TIMEOUT
from agentic_ai.models import ToolCallLog


def get_all_cases() -> Dict[str, Any]:
    """Fetch all indexed cases and metadata from Main Backend (Port 8000)."""
    t0 = time.time()
    try:
        resp = requests.get(f"{MAIN_BACKEND_URL}/api/cases", timeout=HTTP_TIMEOUT)
        data = resp.json() if resp.status_code == 200 else {"error": resp.text}
        latency = (time.time() - t0) * 1000
        return {
            "success": resp.status_code == 200,
            "data": data,
            "count": len(data.get("cases", [])) if isinstance(data, dict) else len(data) if isinstance(data, list) else 0,
            "latency_ms": latency
        }
    except Exception as e:
        return {"success": False, "error": str(e), "latency_ms": (time.time() - t0) * 1000}


def get_case_details(case_file: str) -> Dict[str, Any]:
    """Retrieve full structured analysis of a specific case from Port 8000."""
    t0 = time.time()
    try:
        resp = requests.get(f"{MAIN_BACKEND_URL}/api/case/{case_file}", timeout=HTTP_TIMEOUT)
        data = resp.json() if resp.status_code == 200 else {"error": resp.text}
        return {
            "success": resp.status_code == 200,
            "data": data,
            "case_file": case_file,
            "latency_ms": (time.time() - t0) * 1000
        }
    except Exception as e:
        return {"success": False, "error": str(e), "latency_ms": (time.time() - t0) * 1000}


def search_indian_kanoon_direct(query: str, page_num: int = 1) -> Dict[str, Any]:
    """Search Indian Kanoon through the Main Backend (Port 8000)."""
    t0 = time.time()
    try:
        payload = {"query": query, "pagenum": page_num}
        resp = requests.post(f"{MAIN_BACKEND_URL}/api/ik-search", json=payload, timeout=HTTP_TIMEOUT)
        data = resp.json() if resp.status_code == 200 else {"error": resp.text}
        return {
            "success": resp.status_code == 200,
            "data": data,
            "query": query,
            "latency_ms": (time.time() - t0) * 1000
        }
    except Exception as e:
        return {"success": False, "error": str(e), "latency_ms": (time.time() - t0) * 1000}


def search_google_legal(query: str) -> Dict[str, Any]:
    """Execute live legal Google/SerpAPI search via Port 8000."""
    t0 = time.time()
    try:
        resp = requests.post(f"{MAIN_BACKEND_URL}/api/google-search", json={"query": query}, timeout=HTTP_TIMEOUT)
        data = resp.json() if resp.status_code == 200 else {"error": resp.text}
        return {
            "success": resp.status_code == 200,
            "data": data,
            "query": query,
            "latency_ms": (time.time() - t0) * 1000
        }
    except Exception as e:
        return {"success": False, "error": str(e), "latency_ms": (time.time() - t0) * 1000}


def search_research_vectors(query: str, top_k: int = 5) -> Dict[str, Any]:
    """Search the Research Semantic Vector Store (Port 8001)."""
    t0 = time.time()
    try:
        resp = requests.post(
            f"{RESEARCH_BACKEND_URL}/api/search/query",
            json={"query": query, "top_k": top_k},
            timeout=HTTP_TIMEOUT
        )
        data = resp.json() if resp.status_code == 200 else {"error": resp.text}
        return {
            "success": resp.status_code == 200,
            "data": data,
            "query": query,
            "latency_ms": (time.time() - t0) * 1000
        }
    except Exception as e:
        return {"success": False, "error": str(e), "latency_ms": (time.time() - t0) * 1000}


def get_research_history() -> Dict[str, Any]:
    """Retrieve document research library from Port 8001."""
    t0 = time.time()
    try:
        resp = requests.get(f"{RESEARCH_BACKEND_URL}/api/history", timeout=HTTP_TIMEOUT)
        data = resp.json() if resp.status_code == 200 else {"error": resp.text}
        return {
            "success": resp.status_code == 200,
            "data": data,
            "latency_ms": (time.time() - t0) * 1000
        }
    except Exception as e:
        return {"success": False, "error": str(e), "latency_ms": (time.time() - t0) * 1000}


def add_case_remark(file_hash: str, remark: str, tag: str = "agent_note") -> Dict[str, Any]:
    """Save an analytical remark/annotation to a document in Port 8001."""
    t0 = time.time()
    try:
        payload = {"file_hash": file_hash, "remark": remark, "tag": tag}
        resp = requests.post(f"{RESEARCH_BACKEND_URL}/api/remarks", json=payload, timeout=HTTP_TIMEOUT)
        data = resp.json() if resp.status_code == 200 else {"error": resp.text}
        return {
            "success": resp.status_code == 200,
            "data": data,
            "latency_ms": (time.time() - t0) * 1000
        }
    except Exception as e:
        return {"success": False, "error": str(e), "latency_ms": (time.time() - t0) * 1000}

