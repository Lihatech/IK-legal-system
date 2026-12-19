# Project handover

Workspace: `D:\LIHATECH\indian kanoon legal system`

## Start here on the new machine

Open this folder in Codex and ask: "Read PROJECT_HANDOVER.md, inspect the current code, and continue from the outstanding checks. Preserve existing work."

The working tree contains substantial uncommitted changes. Transfer the full working folder, including untracked files and application data; a Git clone alone may omit them. Stop services before copying SQLite databases and histories. Transfer `.env` privately. Recreate Python virtual environments and Node dependencies rather than copying them. Keeping the same absolute workspace path will help existing source-file references.

## Services

| Port | Module | Main location |
|---|---|---|
| 8000 | Case Comprehension and shared IK/web search endpoints | backend/api.py |
| 8001 | Document Reference | rbackend/backend.py |
| 8002 | Legal QA | Legal_QA/legal-qa-system/backend/app.py |
| 8003 | Summary Extractor | Legal_Summary/backend/app.py |
| 8004 | Document Retrieval / acquisition | indiankanoon-mcp/ui/app.py |
| 8005 | Evaluation | evaluation/api.py |
| 8006 | Agentic AI | agentic_ai/api.py |
| 5173 | React frontend | front-end |

`start_all.bat` contains the existing launch commands. Confirm current dependency requirements and installed Python version before reinstalling. Several modules have their own requirements files. The shared IK/web adapters call the main backend on port 8000; they reuse Agentic source-reading code but do not require the Agentic server on port 8006.

## User preferences and evaluation decisions

- Keep changes focused. Avoid extensive tests and repeated full test runs; the user prefers to test in the application.
- Automatic evaluation is the current approach; do not require human annotation to run it.
- Similarity estimates must not be described as verified legal relevance, factual correctness or completeness.
- Existing reviewed benchmarks are retained in the backend. Do not delete old reviews, saved outputs, databases or raw telemetry.
- Preserve module back buttons and Workspace/Evaluation tabs.

## Current evaluation implementation

Legal QA and retrieval evaluation use `sentence-transformers/all-mpnet-base-v2`, a default cosine threshold of 0.50, and an evaluation cutoff of K=5. Per-question metrics and aggregate averages are shown. Recall requires a matching collection or an explicitly scoped candidate pool. Missing history is excluded rather than treated as a genuine zero retrieval result.

Duplicate Legal QA captures are combined in the derived evaluation view by `evaluation/qa_runs.py`. New searches share the answer run ID through `evaluation/capture.py`. Historical matching is conservative: matching question, ranked IDs and nearby timestamps. Genuine repeated attempts and raw records remain preserved. The user still needs to verify this in the UI.

Summary and Case Comprehension now use automatic source-based metrics:

- Source Alignment: output statements whose best cosine match with saved source passages meets the threshold, divided by output statements.
- Source Coverage: unique saved source windows matched by an output statement, divided by saved source windows. Summaries and individual extraction fields are not expected to cover the entire judgment.
- Semantic Similarity: mean best source cosine score per output statement.
- Case Comprehension also retains Field Presence.

Implementation: `evaluation/source_alignment.py`, `evaluation/module_reports.py`, and `evaluation/automatic_retrieval.py`. Comparisons run in the background and are cached in the existing SQLite coverage cache. New summaries retain full source text. Old outputs without saved source text remain unavailable with an explanation. The frontend shows Calculating indicators for actual pending work; it must not show endless loading for missing inputs.

## Latest feature: shared source fallback across modules

Implemented in `legal_sources.py`: knowledge base -> Indian Kanoon -> readable official web sources. A model checks whether actual source text supports the task before it is selected. This source-selection check is separate from cosine-based evaluation. Source text is treated as untrusted data.

- Legal QA: weak or unsupported general-KB results fall back to IK, then official web sources. Actual external passages, source URLs and route history are saved. Selected-document QA remains scoped to its selected document.
- Document Reference: uses the shared chain. Local search results retain their existing shape; external result details can read saved source snapshots.
- Case Comprehension: Find a judgment control searches sources, then Analyze this judgment processes the saved source into normal case history.
- Summary: Find a judgment can generate quick or detailed summaries from saved evidence.
- Document Retrieval: shared discovery and extracted-text downloads are added above its existing acquisition UI. Extracted text downloads are `.txt`, not original PDFs; original source links are also shown.
- Existing Agentic workflow logic was not replaced.

New shared UI: `front-end/src/components/sources/SourceFinder.jsx` and its CSS. Route details are also displayed in QA answers and Document Reference search results.

New main-backend endpoints: POST `/api/source-search`, GET `/api/source/<identity>`, POST `/api/analyze-source`. New Summary endpoint: POST `/api/summarize/source`.

Readable source snapshots are stored under `source_cache/` (Git-ignored). Selected external evidence is also offered to the existing acquired-source vector cache; cache failures are reported without discarding readable evidence. Official-domain checks, URL validation, redirect checks and PDF/HTML parsing reuse `agentic_ai/acquisition.py`.

## Outstanding checks and limitations

- Latest source fallback changes passed Python/JSX syntax checks before the final small compatibility edits and four offline fallback-order checks in `test_legal_sources.py`. The offline checks use mocked adapters and make no network/model calls.
- Full frontend build exceeded the tool time limit. Its final success was not confirmed. Recheck the build once the machine is responsive.
- Live IK/web/source-to-summary/source-to-analysis workflows have NOT been verified after these changes. Do not claim they passed.
- Earlier official-web tests hit India Code timeouts, unreadable landing pages/PDFs and search failures. Adding the shared route does not establish that those website problems are resolved.
- Document Reference previously had a local K=5 versus IK limit=2 discrepancy. The new shared external search reviews up to five readable candidates, but historical results and Recall collection mismatches still require separate assessment. Do not claim its evaluation is fixed by the routing change.
- Confirm source-backed quick/detailed summary buttons, saved history, source citations and QA evaluation records using a new question. Exact cached QA questions may reopen an existing answer instead of rerunning retrieval.
- Restart backends 8000-8004 and refresh the frontend to load the latest source-search changes; restart 8005 for evaluation code changes.

## Small manual test

Use the local Goverdhan judgment PDF if available. For QA ask: "In Goverdhan & Anr. v. State of Chhattisgarh, 2025 INSC 47, what was the final decision? Cite supporting passages from the judgment."

For discovery in Summary or Case Comprehension enter the case title and citation, inspect Sources checked, then process the selected judgment. Verify the new saved output appears under Evaluation / Latest first and transitions from Calculating to its available scores.

## Data to retain

Preserve uploaded PDFs/downloads, `backend/Results`, Summary history, QA JSON stores and FAISS metadata/indexes, `rbackend` indexes/metadata, all evaluation datasets/records/results/SQLite files, Agentic runtime evidence/source caches, and `source_cache`. Do not copy only tracked code. Recreate machine-specific `venv`, `node_modules` and runtime package installations. Locally cached embedding models may also need downloading or transferring separately.

This file is a continuation guide, not a full chat transcript. Codex account sign-in and project-file transfer are separate. Back up local Codex history separately if the full transcript is needed; do not assume manually copying its internal data is a supported chat import.
