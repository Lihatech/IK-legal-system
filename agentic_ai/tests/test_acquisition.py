import json
import tempfile
import subprocess
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from agentic_ai.acquisition import document, choose_source, safe_url, cache_source, vector_candidates, qa_vector_ids, fetch_source, allowed_source_url, _official_search_queries, search_candidates
from agentic_ai.simple_document import DocumentGraph


TEXT = "The agreement lasts twelve months. The parties agreed to a fixed term and monthly invoicing. " * 2
DOC = document([TEXT], "Test agreement", "qa_vector_db")


class Model:
    def invoke(self, messages):
        system, payload = messages[0][1], json.loads(messages[1][1])
        if system.startswith("Grade EACH"):
            result = {"grades": [{"id": c["id"], "label": "supported"} for c in payload["claims"]]}
        elif system.startswith("Convert the request"):
            result = {"query": "test agreement duration"}
        else:
            result = {"answerability": "answered", "claims": [{"kind": "answer", "text": "The agreement lasts twelve months.", "evidence": [{"passage_id": "p1s1"}]}]}
        return SimpleNamespace(content=json.dumps(result))


class AcquisitionTests(unittest.TestCase):
    def workflow(self, folder):
        return DocumentGraph(model=Model(), checkpoint_path=Path(folder)/"checkpoint.sqlite")

    def test_vector_hit_skips_all_network_search(self):
        with tempfile.TemporaryDirectory() as folder:
            workflow = self.workflow(folder)
            try:
                with patch("agentic_ai.acquisition.vector_candidates", return_value=([DOC], [])), patch("agentic_ai.acquisition.choose_source", return_value=DOC), patch("agentic_ai.acquisition.search_candidates") as search:
                    result = workflow.execute_workflow("How long is the agreement?", context_data={"_job_id": "hit"})
                search.assert_not_called()
                self.assertEqual(result.workflow_status, "awaiting_review")
                self.assertIn("twelve months", result.final_response)
                stages = [e["stage"] for e in workflow.progress["hit"]["events"]]
                self.assertIn("Search vector databases", stages)
                self.assertNotIn("Search Indian Kanoon", stages)
            finally:
                workflow.connection.close()

    def test_insufficient_vectors_then_kanoon_hit_no_web(self):
        with tempfile.TemporaryDirectory() as folder:
            workflow = self.workflow(folder)
            try:
                with patch("agentic_ai.acquisition.vector_candidates", return_value=([DOC], [])), patch("agentic_ai.acquisition.choose_source", side_effect=[None, DOC]), patch("agentic_ai.acquisition.search_candidates", return_value=([DOC], [])) as search, patch("agentic_ai.acquisition.cache_source") as cache:
                    result = workflow.execute_workflow("How long is the agreement?")
                self.assertEqual(result.workflow_status, "awaiting_review")
                self.assertEqual([call.args[1] for call in search.call_args_list], ["indian_kanoon"])
                self.assertEqual(search.call_args.args[0], "test agreement duration")
                cache.assert_called_once()
            finally:
                workflow.connection.close()

    def test_kanoon_miss_then_web_hit(self):
        with tempfile.TemporaryDirectory() as folder:
            workflow = self.workflow(folder)
            try:
                with patch("agentic_ai.acquisition.vector_candidates", return_value=([], [])), patch("agentic_ai.acquisition.choose_source", side_effect=[None, None, DOC]), patch("agentic_ai.acquisition.search_candidates", side_effect=[([], []), ([DOC], [])]) as search, patch("agentic_ai.acquisition.cache_source"):
                    result = workflow.execute_workflow("How long is the agreement?")
                self.assertEqual(result.workflow_status, "awaiting_review")
                self.assertEqual([call.args[1] for call in search.call_args_list], ["indian_kanoon", "web"])
            finally:
                workflow.connection.close()

    def test_no_source_never_runs_specialists(self):
        with tempfile.TemporaryDirectory() as folder:
            workflow = self.workflow(folder)
            try:
                with patch("agentic_ai.acquisition.vector_candidates", return_value=([], [])), patch("agentic_ai.acquisition.choose_source", return_value=None), patch("agentic_ai.acquisition.search_candidates", return_value=([], [])):
                    result = workflow.execute_workflow("How long is the agreement?")
                self.assertEqual(result.workflow_status, "blocked")
                self.assertTrue(all(s.agent_name == "document_retrieval_agent" for s in result.execution_steps))
                self.assertFalse(result.requires_approval)
            finally:
                workflow.connection.close()

    def test_broken_verifier_is_not_treated_as_database_miss(self):
        with tempfile.TemporaryDirectory() as folder:
            workflow = self.workflow(folder)
            try:
                with patch("agentic_ai.acquisition.vector_candidates", return_value=([DOC], [])), patch("agentic_ai.acquisition.choose_source", side_effect=TimeoutError), patch("agentic_ai.acquisition.search_candidates") as search:
                    result = workflow.execute_workflow("How long is the agreement?")
                self.assertEqual(result.workflow_status, "blocked")
                self.assertIn("sufficiency check unavailable", result.final_response)
                search.assert_not_called()
            finally:
                workflow.connection.close()

    def test_manual_agent_selection_is_honoured(self):
        with tempfile.TemporaryDirectory() as folder:
            workflow = self.workflow(folder)
            try:
                with patch("agentic_ai.acquisition.vector_candidates", return_value=([DOC], [])), patch("agentic_ai.acquisition.choose_source", return_value=DOC):
                    result = workflow.execute_workflow("Summarize the agreement", requested_modules=["judgment_summarization_agent", "legal_qa_agent"])
                self.assertEqual(result.workflow_status, "awaiting_review")
                self.assertEqual(result.planned_agents, ["document_retrieval_agent", "judgment_summarization_agent", "legal_qa_agent"])
                executed = [s.agent_name for s in result.execution_steps]
                self.assertNotIn("reference_agent", executed)
                self.assertNotIn("case_processing_agent", executed)
            finally:
                workflow.connection.close()

    def test_source_sufficiency_rejects_related_case(self):
        seen = []
        def ask(system, payload):
            seen.append(payload["source"]["filename"])
            return {"sufficient": payload["source"]["filename"] == "Exact case"}
        exact = document([TEXT], "Exact case", "indian_kanoon")
        self.assertEqual(choose_source(ask, "Analyze Exact case", [DOC, exact], []), exact)
        self.assertEqual(seen, ["Test agreement", "Exact case"])

    def test_source_url_rejects_private_ip_and_non_https(self):
        with patch("socket.getaddrinfo", return_value=[(None, None, None, None, ("127.0.0.1", 443))]):
            with self.assertRaises(ValueError):
                safe_url("https://localhost/")
        with self.assertRaises(ValueError):
            safe_url("http://example.com/")

    def test_retrieved_source_cache_is_idempotent_and_searchable(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch("agentic_ai.acquisition.CACHE", Path(folder)/"sources.sqlite"), patch("agentic_ai.acquisition.embedding", return_value=[1.0, 0.0]) as embed, patch("agentic_ai.acquisition.PROJECT_ROOT", Path(folder)):
                cache_source(DOC)
                cache_source(DOC)
                self.assertEqual(embed.call_count, 1)
                matches, notes = vector_candidates("agreement")
                self.assertEqual(len(matches), 1)
                self.assertEqual(matches[0]["source"]["sha256"], DOC["source"]["sha256"])
                self.assertEqual(notes, [])

    def test_qa_worker_has_a_deadline_and_no_new_console(self):
        with patch("agentic_ai.acquisition.subprocess.run", return_value=SimpleNamespace(stdout="[0, 2]")) as run:
            self.assertEqual(qa_vector_ids("case query"), [0, 2])
        self.assertEqual(run.call_args.kwargs["timeout"], 45)
        self.assertEqual(run.call_args.kwargs["env"]["HF_HUB_OFFLINE"], "1")

    def test_qa_timeout_checks_indexed_text_without_model_download(self):
        import faiss
        import numpy as np
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            store = folder/"Legal_QA"/"legal-qa-system"/"backend"
            store.mkdir(parents=True)
            index = faiss.IndexFlatL2(2)
            index.add(np.asarray([[1.0, 0.0]], dtype="float32"))
            faiss.write_index(index, str(store/"legal_vectors.faiss"))
            (store/"cases_metadata.json").write_text(json.dumps({"chunks": [{"case_id": "agreement", "case_name": "Test agreement", "text": TEXT}]}))
            with patch("agentic_ai.acquisition.PROJECT_ROOT", folder), patch("agentic_ai.acquisition.CACHE", folder/"cache.sqlite"), patch("agentic_ai.acquisition.qa_vector_ids", side_effect=subprocess.TimeoutExpired("worker", 45)):
                matches, notes = vector_candidates("agreement duration")
            self.assertEqual(len(matches), 1)
            self.assertIn("checking indexed text by keywords", notes[0])
            self.assertEqual(matches[0]["source"]["page_labels"]["1"], "Stored KB excerpt 1")

    def test_web_source_is_actual_page_text_not_search_snippet(self):
        class Response:
            is_redirect = False
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def raise_for_status(self): pass
            def iter_content(self, size):
                yield b"<html><nav>Unrelated navigation</nav><main><p>The appeals are allowed.</p></main></html>"
        with patch("agentic_ai.acquisition.safe_url"), patch("requests.Session.get", return_value=Response()):
            source = fetch_source("https://www.sci.gov.in/judgment", "Judgment", "web")
        self.assertEqual(source["pages"], ["The appeals are allowed."])
        self.assertEqual(source["source"]["page_labels"]["1"], "Web source text (unpaginated)")

    def test_official_source_allowlist_uses_domain_boundaries(self):
        self.assertTrue(allowed_source_url("https://www.indiacode.nic.in/act", "web"))
        self.assertTrue(allowed_source_url("https://egazette.nic.in/document.pdf", "web"))
        self.assertFalse(allowed_source_url("https://fakegov.in/document.pdf", "web"))
        self.assertFalse(allowed_source_url("https://example.com/indiacode", "web"))

    def test_official_queries_focus_on_instrument_and_section(self):
        queries = _official_search_queries("Using only the official India Code text of the Digital Personal Data Protection Act, 2023, explain duties under Section 8.")
        self.assertIn('"Digital Personal Data Protection Act, 2023" Section 8 site:indiacode.nic.in', queries)
        self.assertTrue(all("site:" in query for query in queries))

    def test_search_reviews_five_readable_kanoon_candidates(self):
        class SearchResponse:
            def raise_for_status(self): pass
            def json(self):
                return {"success": True, "results": [{"tid": str(index), "title": f"Candidate {index}"} for index in range(1, 6)]}
        with patch("agentic_ai.acquisition.requests.post", return_value=SearchResponse()), patch("agentic_ai.acquisition.fetch_source", side_effect=lambda url, title, origin: document([TEXT], title, origin, url=url)):
            docs, notes = search_candidates("Exact Case on 1 January 2020", "indian_kanoon")
        self.assertEqual(len(docs), 5)
        self.assertEqual(notes, [])

    def test_job_api_exposes_history_and_selected_agents(self):
        from fastapi.testclient import TestClient
        from agentic_ai import api
        with tempfile.TemporaryDirectory() as folder:
            workflow = self.workflow(folder)
            try:
                with patch.object(api, "orchestrator", workflow), patch("agentic_ai.acquisition.vector_candidates", return_value=([DOC], [])), patch("agentic_ai.acquisition.choose_source", return_value=DOC), TestClient(api.app) as client:
                    response = client.post("/api/agent/jobs", json={"message": "Summarize the agreement", "requested_modules": ["judgment_summarization_agent"]})
                    self.assertEqual(response.status_code, 202)
                    deadline = time.monotonic()+10
                    while True:
                        job = client.get("/api/agent/jobs/"+response.json()["job_id"]).json()
                        if job["status"] != "running" or time.monotonic() > deadline:
                            break
                        time.sleep(.05)
                    self.assertEqual(job["status"], "completed")
                    self.assertEqual(job["response"]["workflow_status"], "awaiting_review")
                    self.assertTrue(job["progress"]["events"])
                    self.assertEqual(job["response"]["planned_agents"], ["document_retrieval_agent", "judgment_summarization_agent"])
            finally:
                workflow.connection.close()

    def test_unknown_agent_is_rejected_before_job_start(self):
        from fastapi.testclient import TestClient
        from agentic_ai.api import app
        with TestClient(app) as client:
            self.assertEqual(client.post("/api/agent/jobs", json={"message": "Summarize", "requested_modules": ["unknown"]}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
