"""
agentic_ai/api.py
─────────────────
FastAPI microservice for the Agentic AI Judicial Assistance System.
Runs on Port 8006 and provides REST endpoints for the Judicial Assistance Interface.
"""

import sys
from pathlib import Path

CURRENT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CURRENT_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

from fastapi import FastAPI, HTTPException, BackgroundTasks, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from typing import Dict, Any, List, Optional
import requests
import uvicorn
import logging
import threading
import hashlib
import json
import uuid
import re

from agentic_ai.config import (
    AGENTIC_AI_PORT,
    AGENTIC_AI_HOST,
    OPENAI_MODEL,
    OPENAI_API_KEY,
    MAIN_BACKEND_URL,
    RESEARCH_BACKEND_URL,
    LEGAL_QA_URL,
    SUMMARY_URL,
    DOC_RETRIEVAL_URL,
    EVALUATION_URL
)
from agentic_ai.models import (
    AgentChatRequest,
    AgentChatResponse,
    WorkflowRequest,
    HumanReviewRequest,
    SystemStatusResponse
)
from agentic_ai.graph_workflow import orchestrator
from agentic_ai.tools.semantic_kb_tools import unified_semantic_search

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("agentic_ai.api")
jobs = {}
job_request_keys = {}
job_lock = threading.Lock()
WORKFLOW_CACHE_FILE = PROJECT_ROOT / "agentic_ai" / "runtime" / "workflow_cache.json"


def _canonical_workflow_key(req: AgentChatRequest) -> str:
    context = dict(req.context_data or {})
    file_path = context.get("file_path")
    if file_path:
        try:
            source_file = Path(file_path)
            context["file_path"] = {
                "name": source_file.name,
                "sha256": hashlib.sha256(source_file.read_bytes()).hexdigest(),
            }
        except (OSError, ValueError):
            context["file_path"] = str(file_path).strip().lower()
    payload = {
        "workflow_version": "task_aware_structured_reports_v4_evaluation_evidence",
        "message": re.sub(r"\s+", " ", req.message).strip().casefold(),
        "context": context,
        "requested_modules": sorted(req.requested_modules or []),
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _load_workflow_cache() -> Dict[str, Any]:
    try:
        return json.loads(WORKFLOW_CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}


def _save_workflow_cache(cache: Dict[str, Any]) -> None:
    WORKFLOW_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    trimmed = dict(list(cache.items())[-100:])
    temporary = WORKFLOW_CACHE_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(trimmed, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(WORKFLOW_CACHE_FILE)

app = FastAPI(
    title="Agentic AI Judicial Assistance System",
    description="Multi-agent orchestrator coordinating Case Processing, Document Retrieval, Summarization, and Legal QA.",
    version="2.0.0"
)

# Enable CORS for frontend Vite server (5173) and any local origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def root():
    return {
        "system": "Agentic AI Judicial Assistance System",
        "status": "online",
        "port": AGENTIC_AI_PORT,
        "docs": f"http://localhost:{AGENTIC_AI_PORT}/docs"
    }


@app.get("/api/agent/status", response_model=SystemStatusResponse)
def get_system_status():
    """Verify health and connectivity of all 4 specialized agents and 5 backend modules."""
    import concurrent.futures

    endpoints = {
        "Main Backend (8000)": f"{MAIN_BACKEND_URL}/api/cases",
        "Research Backend (8001)": f"{RESEARCH_BACKEND_URL}/api/history",
        "Legal QA Backend (8002)": f"{LEGAL_QA_URL}/api/stats",
        "Summary Backend (8003)": f"{SUMMARY_URL}/api/history",
        "Doc Retrieval (8004)": f"{DOC_RETRIEVAL_URL}/",
        "Evaluation API (8005)": f"{EVALUATION_URL}/api/eval/health"
    }

    module_health = {}

    def check_endpoint(item):
        name, url = item
        try:
            r = requests.get(url, timeout=1.2)
            return name, {"online": 200 <= r.status_code < 300, "status_code": r.status_code}
        except Exception as e:
            return name, {"online": False, "error": str(e)}

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
        results = executor.map(check_endpoint, endpoints.items())
        for name, res in results:
            module_health[name] = res

    agents_list = [
        {
            "id": "case_processing_agent",
            "name": "Case Processing Agent",
            "role": "Document intake, entity extraction, statute & section parsing",
            "modules": ["Port 8000 (Main)", "Port 8001 (Research)"],
            "human_approval": True,
            "status": "active"
        },
        {
            "id": "document_retrieval_agent",
            "name": "Document Retrieval Agent",
            "role": "Indian Kanoon search, judgment downloads, automated KB indexing",
            "modules": ["Port 8004 (MCP Scraper)", "Port 8002 (KB Indexer)"],
            "human_approval": False,
            "status": "active"
        },
        {
            "id": "judgment_summarization_agent",
            "name": "Judgment Summarization Agent",
            "role": "Executive briefs, ratio decidendi extraction, multilingual summaries",
            "modules": ["Port 8003 (Summary Extractor)"],
            "human_approval": False,
            "status": "active"
        },
        {
            "id": "legal_qa_agent",
            "name": "Legal Question Answering Agent",
            "role": "RAG-based legal question answering, statutory cross-referencing",
            "modules": ["Port 8002 (Legal QA System)"],
            "human_approval": True,
            "status": "active"
        }
    ]

    return SystemStatusResponse(
        agentic_system="online",
        agents=agents_list,
        modules=module_health,
        llm_connected=bool(OPENAI_API_KEY),
        model_name=OPENAI_MODEL
    )


@app.post("/api/agent/chat", response_model=AgentChatResponse)
def agent_chat(req: AgentChatRequest):
    """Main Agentic Chat endpoint coordinating the 4 agents and 5 modules."""
    logger.info(f"Received Agentic Request: {req.message[:80]}...")
    try:
        response = orchestrator.execute_workflow(
            user_request=req.message,
            conversation_id=req.conversation_id,
            context_data=req.context_data,
            requested_modules=req.requested_modules
        )
        return response
    except Exception as e:
        logger.error(f"Error executing agent workflow: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/agent/jobs", status_code=202)
def start_agent_job(req: AgentChatRequest):
    request_key = _canonical_workflow_key(req)
    with job_lock:
        if not req.force_rerun:
            active_job_id = job_request_keys.get(request_key)
            if active_job_id and jobs.get(active_job_id, {}).get("status") == "running":
                return {"job_id": active_job_id, "reused_existing": True, "reuse_type": "running"}

            cached = _load_workflow_cache().get(request_key)
            if cached and cached.get("response"):
                cached_job_id = str(uuid.uuid4())
                cached_progress = cached.get("progress") or {
                    "stage": "Reused completed workflow",
                    "next": "Review the saved result or run again",
                    "events": [{
                        "stage": "Reused completed workflow",
                        "detail": "No retrieval or generation was repeated; this is the previously saved result.",
                        "status": "completed",
                    }],
                    "agents": cached["response"].get("planned_agents", []),
                }
                orchestrator.progress[cached_job_id] = cached_progress
                jobs[cached_job_id] = {
                    "status": "completed",
                    "response": cached["response"],
                    "reused_existing": True,
                }
                return {"job_id": cached_job_id, "reused_existing": True, "reuse_type": "completed"}

    job_id = str(uuid.uuid4())
    with job_lock:
        jobs[job_id] = {"status": "running", "reused_existing": False}
        job_request_keys[request_key] = job_id
    context = dict(req.context_data or {})
    context["_job_id"] = job_id
    def run():
        try:
            result = orchestrator.execute_workflow(req.message, req.conversation_id, context, req.requested_modules)
            response = result.model_dump()
            with job_lock:
                jobs[job_id] = {"status": "completed", "response": response, "reused_existing": False}
                if response.get("workflow_status") not in ("blocked", "failed"):
                    cache = _load_workflow_cache()
                    cache[request_key] = {
                        "response": response,
                        "progress": orchestrator.progress.get(job_id),
                    }
                    _save_workflow_cache(cache)
        except Exception:
            logger.exception("Agent job failed: %s", job_id)
            with job_lock:
                jobs[job_id] = {"status": "failed", "error": "Agent workflow failed. Check the port 8006 server log."}
        finally:
            with job_lock:
                if job_request_keys.get(request_key) == job_id:
                    job_request_keys.pop(request_key, None)
    threading.Thread(target=run, daemon=True).start()
    return {"job_id": job_id, "reused_existing": False}


@app.post("/api/agent/documents")
async def upload_agent_document(file: UploadFile = File(...), force_rerun: bool = Form(False)):
    data = await file.read(30 * 1024 * 1024 + 1)
    if len(data) > 30 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="PDF must be under 30 MB")
    if not (file.filename or "").lower().endswith(".pdf") or not data.startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="Select a readable PDF file")
    folder = PROJECT_ROOT / "agentic_ai" / "runtime" / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', Path(file.filename).name)
    document_hash = hashlib.sha256(data).hexdigest()
    existing_target = next(folder.glob(document_hash + "_*"), None)
    target = existing_target or (folder / (document_hash + "_" + safe_name))
    if existing_target and not force_rerun:
        raise HTTPException(status_code=409, detail={
            "status": "already_exists",
            "message": "This PDF is already available to the agentic assistant.",
            "file_path": str(existing_target),
            "filename": existing_target.name.split('_', 1)[-1],
            "document_hash": document_hash,
        })
    target.write_bytes(data)
    return {"file_path": str(target), "filename": Path(file.filename).name, "document_hash": document_hash, "rerun": force_rerun}


@app.get("/api/agent/jobs/{job_id}")
def get_agent_job(job_id: str):
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Run was interrupted by a server restart. Submit again.")
    return {**jobs[job_id], "progress": orchestrator.progress.get(job_id, {"stage": "Queued for execution"})}


@app.post("/api/agent/workflow", response_model=AgentChatResponse)
def execute_predefined_workflow(req: WorkflowRequest):
    """Execute pre-configured multi-agent workflows."""
    context = {}
    if req.court: context["court"] = req.court
    if req.year: context["year"] = req.year
    if req.month: context["month"] = req.month
    if req.file_path: context["file_path"] = req.file_path
    if req.preferences: context["preferences"] = req.preferences

    workflow_prompts = {
        "case_intake": (
            f"Perform complete Case Intake & Analysis on {req.file_path or 'available case'}. "
            "Extract parties, legal issues, sections invoked, and generate an executive summary."
        ),
        "judgment_qa": (
            f"Retrieve judgments related to '{req.query or 'Section 302 IPC'}' from {req.court}, "
            "summarize the core ratio decidendi, and answer the key legal questions regarding its application."
        ),
        "precedent_search": (
            f"Conduct federated precedent research across knowledge bases for: '{req.query or req.input_text}'. "
            "Verify citations, cross-reference relevant statutes, and synthesize judicial guidance."
        ),
        "statutory_compliance": (
            f"Analyze statutory compliance and case principles for query: '{req.query or req.input_text}'. "
            "Identify required judicial review points and present a balanced legal assessment."
        )
    }

    prompt = workflow_prompts.get(req.workflow_type, f"Execute workflow {req.workflow_type}: {req.input_text or req.query}")
    return orchestrator.execute_workflow(user_request=prompt, context_data=context)


@app.post("/api/agent/review")
def review_agent_action(req: HumanReviewRequest):
    """Human Review & Approval endpoint (Human-in-the-Loop)."""
    res = orchestrator.process_human_review(
        task_id=req.task_id,
        action=req.action,
        feedback=req.feedback,
        modified_data=req.modified_data
    )
    if not res.get("success"):
        raise HTTPException(status_code=404, detail=res.get("error"))
    reviewed_response = res.get("response")
    if reviewed_response:
        with job_lock:
            cache = _load_workflow_cache()
            changed = False
            for entry in cache.values():
                if entry.get("response", {}).get("task_id") == req.task_id:
                    entry["response"] = reviewed_response
                    changed = True
            if changed:
                _save_workflow_cache(cache)
    return res


@app.get("/api/agent/tasks")
def get_recent_tasks():
    """Retrieve history of agentic tasks and agent-to-agent execution logs."""
    return {
        "count": len(orchestrator.tasks_store),
        "tasks": list(orchestrator.tasks_store.values())[-100:]
    }


@app.get("/api/agent/tools")
def get_tools_catalog():
    """Catalog of all microservice tools exposed to the agentic network."""
    return {
        "tools": [
            {"name": "get_all_cases", "module": "Main Backend (8000)", "desc": "List all parsed cases & structured summaries"},
            {"name": "get_case_details", "module": "Main Backend (8000)", "desc": "Fetch complete parsed legal facts, statutes & citations"},
            {"name": "search_research_vectors", "module": "Research Backend (8001)", "desc": "FAISS semantic similarity search over legal docs"},
            {"name": "add_case_remark", "module": "Research Backend (8001)", "desc": "Save judge notes & analytical remarks"},
            {"name": "query_legal_qa", "module": "Legal QA Backend (8002)", "desc": "RAG question answering with grounded citations"},
            {"name": "trigger_kb_indexing", "module": "Legal QA Backend (8002)", "desc": "Automatically chunk & index judgment PDFs into FAISS"},
            {"name": "submit_answer_review", "module": "Legal QA Backend (8002)", "desc": "Judicial review & approval submission"},
            {"name": "summarize_pdf_document", "module": "Summary Backend (8003)", "desc": "Quick & detailed ratio decidendi summarization"},
            {"name": "get_downloaded_judgments", "module": "Doc Retrieval (8004)", "desc": "List local repository of downloaded court judgments"},
            {"name": "download_kanoon_batch", "module": "Doc Retrieval (8004)", "desc": "Scrape judgments directly from Indian Kanoon"}
        ]
    }


@app.get("/api/agent/semantic-search")
def run_semantic_search(query: str, top_k: int = 5):
    """Federated Semantic Knowledge Base query across all 5 modules."""
    return unified_semantic_search(query=query, top_k=top_k)


if __name__ == "__main__":
    logger.info("=" * 60)
    logger.info("⚖️ Starting Agentic AI Judicial Assistance Orchestrator")
    logger.info("=" * 60)
    logger.info(f"✅ Listening on http://localhost:{AGENTIC_AI_PORT}")
    logger.info(f"✅ Interactive API Docs: http://localhost:{AGENTIC_AI_PORT}/docs")
    logger.info("=" * 60)
    # Keep long-running graph jobs alive during local edits and avoid watching
    # the isolated dependency tree and checkpoint files under runtime/.
    uvicorn.run(app, host=AGENTIC_AI_HOST, port=AGENTIC_AI_PORT, reload=False)
