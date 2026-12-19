"""
agentic_ai/tools/semantic_kb_tools.py
─────────────────────────────────────
Unified Semantic Knowledge Base accessor coordinating:
- FAISS Vector DBs (Port 8001 & Port 8002)
- Case Metadata Indices (Port 8000)
- Local Document Repository (Port 8004)
- Summary Archives (Port 8003)
"""

import time
from typing import Dict, Any, List
from agentic_ai.tools.case_processing_tools import search_research_vectors, get_all_cases
from agentic_ai.tools.qa_tools import query_legal_qa
from agentic_ai.tools.retrieval_tools import get_downloaded_judgments
from agentic_ai.tools.summarization_tools import get_summary_history


def unified_semantic_search(query: str, top_k: int = 5) -> Dict[str, Any]:
    """Execute a federated semantic search across all knowledge layers."""
    t0 = time.time()
    results = {
        "query": query,
        "research_vectors": [],
        "case_index_matches": [],
        "qa_knowledge_base": None,
        "local_judgments": [],
        "summaries": []
    }

    # 1. Search Research Vector DB (Port 8001)
    res_vec = search_research_vectors(query, top_k=top_k)
    if res_vec.get("success"):
        results["research_vectors"] = res_vec.get("data", {}).get("results", [])

    # 2. Search Legal QA RAG System (Port 8002)
    qa_res = query_legal_qa(query)
    if qa_res.get("success"):
        results["qa_knowledge_base"] = qa_res.get("data")

    # 3. Match against processed Case Index (Port 8000)
    cases_res = get_all_cases()
    if cases_res.get("success"):
        all_cases = cases_res.get("data", {}).get("cases", [])
        q_lower = query.lower()
        matched = []
        for c in all_cases:
            title = str(c.get("title", "") or c.get("Case Title & Citation", "")).lower()
            if any(term in title for term in q_lower.split() if len(term) > 3):
                matched.append(c)
        results["case_index_matches"] = matched[:top_k]

    # 4. Check local downloaded judgements (Port 8004)
    docs_res = get_downloaded_judgments()
    if docs_res.get("success"):
        files = docs_res.get("files", [])
        q_words = [w.lower() for w in query.split() if len(w) > 3]
        matched_docs = [
            f for f in files if any(w in f["filename"].lower() for w in q_words)
        ]
        results["local_judgments"] = matched_docs[:top_k]

    latency = (time.time() - t0) * 1000
    results["latency_ms"] = latency
    results["total_sources_found"] = (
        len(results["research_vectors"]) +
        len(results["case_index_matches"]) +
        len(results["local_judgments"]) +
        (1 if results["qa_knowledge_base"] else 0)
    )
    return results

