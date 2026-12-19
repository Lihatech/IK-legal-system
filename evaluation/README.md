# Evaluation Pipeline — Judicial Insight Engine

## Primary quality evaluation (deterministic-v1)

### Workspace integration and measured metrics

### Real PDF evidence and reference preparation

`pdf_evidence.py` indexes actual PDFs from the configured upload/download folders
into the local SQLite evidence registry `evaluation/evidence.sqlite`. It deduplicates
identical files by SHA256, caches extraction, and stores physical page numbers,
exact passage text and stable passage IDs. Original PDFs are served only from
registered paths inside the workspace after checking the file fingerprint.

The reference editor can select literal PDF passages; the API verifies selected
IDs and exact text before persisting document/page/hash provenance. Human review
requires an explicit checkbox and reviewer name; this is an attributed user review,
not certification of legal qualifications. Merely matching source text does not
certify an answer or label retrieval relevance. Edited references lose their exact
excerpt binding unless the selected text still matches.

The QA candidate editor reads the actual index metadata, with the same stable
source/text IDs used in captured retrieval. It supports grading returned and missed
chunks. When a current-index pool version is supplied, completeness confirmation
requires every current-index chunk to be judged and rejects index-version changes.

`project_references.py` reuses existing `eval_results_Config_*.csv` reference answers
only for exactly normalized question matches with no conflicting references.
It preserves source filenames, rows and hashes and labels them
`existing_project_reference_unverified`. It never overwrites existing references
or claims lawyer approval. Missing references and relevance labels stay missing.
The evidence-readiness panel shows actual coverage and provides an explicit action
to evaluate only the samples that already have references.

Use **Sync saved workspace outputs** in each module to import saved analyses,
QA answers, summaries, retrieval telemetry, acquisition batches or agent runs.
Sync makes no model calls. Unchanged samples keep their references and labels;
changed outputs/rankings invalidate those annotations. Benchmark imports and
previous versions are archived. Missing references are never invented.

New QA and Reference searches record stable content/source IDs, returned order,
passages and measured retrieval latency. QA uses all-mpnet-base-v2 with FlatL2;
Reference uses text-embedding-3-small with FlatL2 and may use external fallback.
Historical QA IDs can be reconstructed from the actual saved passages and order;
historical search timings cannot be reconstructed. Restart the backends after
upgrading so new searches emit these records. Reference returns document-level
results; relevance annotation must use that same unit, not arbitrary chunk IDs.

Precision/MRR/Hit Rate need judgments for the returned top-five results.
Recall/F1/MAP/nDCG additionally require a declared complete judged candidate pool.
The annotation editor shows captured passages with grade selectors; the JSON
judgment field allows adding relevant items the retriever missed.

Performance reports measured mean/P95 retrieval milliseconds. P95 uses linear
interpolation at position 0.95*(N-1). No timing is fabricated for old records.
Document acquisition uses recorded successful/attempted downloads, coverage of
the selected candidate batch, cache-hit rate, metadata completeness and known
text-extraction outcomes. Parsing denominator includes only explicit INDEXED or
FAILED_NO_TEXT outcomes; transport/indexing failures are not labelled parse failures.
Agent execution-step completion measures recorded step status, not legal task
success. Final-answer comparison needs a separate reference answer. Routing,
tool accuracy and legal task success remain future work requiring expected actions
or reviewed outcomes. ANN approximation metrics remain future work for approximate
indexes; current Flat indexes are exact. Throughput requires a controlled load test.

Module Evaluation pages separate **Retrieval quality**, **Generation quality**,
and **Optional AI diagnostics**. Primary quality runs execute
`deterministic_eval.py`; this worker makes zero model calls and does not import
Ragas or OpenAI. Existing Ragas scores are not displayed as primary scores.

Retrieval applies to ranked chunk search in Legal QA and Document Reference.
It requires `retrieved_ids` (unique IDs in returned order), `relevance_labels`
(ID to grade 0–3 for the full judged pool), and `judgments_complete: true`.
Grades >=2 count as relevant for Precision/Recall/F1/MRR/Hit Rate/MAP.
K=5, precision denominator=5 even with fewer returned chunks; AP denominator
is the total relevant pool size. nDCG uses exponential gains and an ideal
ranking from the entire judged pool. Missing judgments are rejected.

Generation applies to Comprehension, QA and Summary. It compares `response`
with `reference` using normalized Exact Match, token Precision/Recall/F1,
unsmoothed corpus BLEU-4 and ROUGE-L F1. Scores except corpus BLEU are macro
means over valid samples. Per-sample BLEU is diagnostic, not averaged into
corpus BLEU. Tokenization retains punctuation; text uses Unicode NFKC,
case folding and collapsed whitespace. These overlap scores do not establish
factual or legal correctness. Reference provenance remains visible.

Use **Review / provide reference answer / retrieval relevance judgments** to
edit one sample with revision checking. **Import a reference / retrieval
benchmark** accepts a JSON object with a `samples` array; it archives the
previous dataset. Imports are user-supplied, never automatically lawyer-certified.
Sample shape:

```json
{"samples":[{"id":"Q1","user_input":"Question","response":"System answer","reference":"Reference answer","retrieved_ids":["C2","C1"],"relevance_labels":{"C1":3,"C2":0,"C3":2},"judgments_complete":true}]}
```

Source-based AI diagnostics remain optional, unselected by default, incur API
usage and are run separately. Benchmarks need human-verified references and
relevance labels before research claims. Existing AI-generated references
are retained with that label. Neither loading a page nor running primary
metrics generates references automatically.

> Automated [Ragas](https://docs.ragas.io/) quality metrics for the four core AI modules of the Legal Case Analysis System.

---

## Overview

| Module | Port | What is evaluated |
|---|---|---|
| **Legal QA** | 8002 | Answer faithfulness, relevancy, context precision/recall, factual correctness |
| **Research** | 8001 | Context precision, recall, entity recall for hybrid FAISS search |
| **Summary** | 8003 | Summary faithfulness and coverage completeness |
| **Comprehension** | 8000 | Per-field extraction accuracy and semantic similarity |

Evaluation results are exposed by a **FastAPI service on port 8005** and visualised in the **React dashboard at `/evaluation`**.

---

## Directory Structure

```
evaluation/
├── DISCOVERY.md          # Phase 0: repo map, decisions, constraints
├── config.py             # Central config (paths, models, budget)
├── requirements.txt      # Pinned dependencies (ragas==0.2.15)
├── build_datasets.py     # Phase 2: calls live backends, generates test datasets
├── run_eval.py           # Phase 3: runs Ragas metrics on datasets
├── api.py                # Phase 4: FastAPI service (port 8005)
├── datasets/             # Generated by build_datasets.py (JSON, gitignored)
│   ├── legal_qa.json
│   ├── research.json
│   ├── summary.json
│   └── comprehension.json
├── results/              # Written by run_eval.py (JSON, served by API)
│   ├── legal_qa.json
│   ├── research.json
│   ├── summary.json
│   └── comprehension.json
└── scripts/
    ├── seed_demo_results.py  # Populate results with demo data (no API needed)
    └── _check.py             # Quick sanity check via HTTP
```

---

## Quick Start

### 1. Prerequisites

All backends started and `.env` files contain a valid `OPENAI_API_KEY`.

```bat
REM Start everything (including evaluation API on 8005)
start_all.bat
```

Or start only the evaluation service:

```bat
start_eval.bat
```

### 2. Instant Demo (no API calls, no backends)

Seed realistic demo results to see the dashboard immediately:

```bat
venv\Scripts\python.exe evaluation\scripts\seed_demo_results.py
```

Then open **http://localhost:5173/evaluation**.

### 3. Real Evaluation

Run both steps in order (or trigger them from the dashboard):

```bat
REM Step 1: build datasets (calls live backends + OpenAI for references)
venv\Scripts\python.exe evaluation\build_datasets.py --module all

REM Step 2: run Ragas metrics (calls OpenAI for judging)
venv\Scripts\python.exe evaluation\run_eval.py --module all
```

Per-module:

```bat
venv\Scripts\python.exe evaluation\build_datasets.py --module legal_qa
venv\Scripts\python.exe evaluation\run_eval.py       --module legal_qa
```

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│  React Frontend  (port 5173)                                 │
│  /evaluation → EvaluationDashboardPage.jsx                   │
│    - RadarChart (multi-module overview)                       │
│    - BarChart (per-metric scores)                            │
│    - BarChart (per-field accuracy, comprehension only)       │
│    - Sample table with flag=low highlighting                 │
│    - ▶ Run Evaluation button → POST /api/eval/run/{module}   │
└───────────────────┬─────────────────────────────────────────┘
                    │ fetch every 10 s
┌───────────────────▼─────────────────────────────────────────┐
│  Evaluation API  (port 8005) — evaluation/api.py             │
│  GET  /api/eval/health                                       │
│  GET  /api/eval/results                (independent metrics) │
│  GET  /api/eval/results/{module}       (full samples)        │
│  GET  /api/eval/results/{module}/samples?flag=low            │
│  GET  /api/eval/status                 (job status)          │
│  GET  /api/eval/glossary               (metric descriptions) │
│  POST /api/eval/run/{module}           (trigger pipeline)    │
│  POST /api/eval/build/{module}         (dataset only)        │
└───────────────────┬─────────────────────────────────────────┘
                    │ subprocess
        ┌───────────┴────────────┐
        │                        │
┌───────▼──────────┐   ┌─────────▼──────────┐
│ build_datasets.py │   │ run_eval.py         │
│  Phase 2          │   │  Phase 3            │
│  - PDF extraction │   │  - Ragas 0.2.15     │
│  - Live backend   │   │  - gpt-4o-mini judge│
│    calls          │   │  - writes results/  │
│  - LLM reference  │   └─────────────────────┘
│    generation     │
└───────────────────┘
```

---

## Metrics by Module

### Legal QA (8002)

| Metric | Description |
|---|---|
| `faithfulness` | Answer is grounded in retrieved chunks |
| `response_relevancy` | Answer is relevant to the question |
| `llm_context_precision_with_reference` | Relevant chunks ranked highly |
| `context_recall` | Reference answer covered by retrieved chunks |
| `factual_correctness` | Factual accuracy vs. reference |
| `cites_page_numbers` *(AspectCritic)* | Response cites page numbers from source |

### Research (8001)

| Metric | Description |
|---|---|
| `llm_context_precision_with_reference` | Relevant results ranked at top |
| `context_recall` | Reference information covered by search results |
| `context_entity_recall` | Named entities in reference appear in context |

### Summary (8003)

| Metric | Description |
|---|---|
| `faithfulness` | Summary grounded in source (SummarizationScore substitute¹) |
| `response_relevancy` | Summary relevant to the case |
| `covers_core_elements` *(AspectCritic)* | Facts + legal issue + decision present |
| `no_invented_details` *(AspectCritic)* | No hallucinated parties/sections/dates |

> ¹ `SummarizationScore` is not available in Ragas 0.2.15. `Faithfulness + ResponseRelevancy` is used instead.

### Comprehension (8000)

| Metric | Description |
|---|---|
| `faithfulness` | Extracted field grounded in source |
| `factual_correctness` | Factual accuracy of extraction vs. reference |
| `semantic_similarity` | Embedding cosine similarity to reference |
| `field_is_complete` *(AspectCritic)* | Field fully captured without omissions |

Per-field breakdown is displayed in a dedicated bar chart.

---

## Configuration

Edit `evaluation/config.py` to control:

| Setting | Default | Effect |
|---|---|---|
| `SAMPLE_LIMIT` | `20` | Max samples per module |
| `JUDGE_MODEL` | `gpt-4o-mini` | OpenAI model for judging |
| `EMBED_MODEL` | `text-embedding-3-small` | Embedding model |
| `MAX_WORKERS` | `4` | Parallel HTTP/LLM calls |
| `SAMPLE_PDFS` | 10 judgments | Corpus for QA/Summary/Comprehension |

---

## Result File Format

`evaluation/results/<module>.json`:

```json
{
  "module": "legal_qa",
  "metadata": {
    "reference_type": "auto_generated",
    "ragas_version": "0.2.15",
    "judge_model": "gpt-4o-mini",
    "run_timestamp": "2026-10-01T10:16:40Z",
    "n_samples": 18,
    "metrics_used": ["faithfulness", "response_relevancy", ...]
  },
  "aggregate": {
    "faithfulness": 0.8123,
    "response_relevancy": 0.7654,
    ...
  },
  "samples": [
    {
      "id": "abc12345",
      "user_input": "What was the main legal issue?",
      "response": "The court held that...",
      "retrieved_contexts": ["...chunk 1...", "...chunk 2..."],
      "reference": "The main issue was...",
      "scores": { "faithfulness": 0.87, ... },
      "flag": "ok"
    }
  ],
  "notes": ["..."]
}
```

`flag` is `"low"` when the sample's mean score < 0.60 (configurable via `LOW_SCORE_THRESHOLD` in `run_eval.py`).

---

## Known Decisions & Constraints

| Decision | Reason |
|---|---|
| Ragas 0.2.15 pinned | Stable `EvaluationDataset` + `SingleTurnSample` API |
| `langchain_community.chat_models.vertexai` stub patched | `langchain-community>=0.3` dropped it; stub prevents import crash |
| `SummarizationScore` substituted | Not available in Ragas 0.2.x; `Faithfulness + ResponseRelevancy` used instead |
| `gpt-4o-mini` as judge | Same model as Legal QA backend — consistent and cost-effective |
| Evaluation runs in batch, not user request path | Avoids latency impact on production backends |
| Reference answers auto-generated by LLM | No human-annotated ground truth exists; treat scores as indicative |
| Port 8005 for eval API | No conflict with existing services (8000–8004) |

---

## Troubleshooting

**Dashboard shows "Evaluation API offline"**
```bat
start_eval.bat
REM or:
venv\Scripts\python.exe -m uvicorn evaluation.api:app --port 8005
```

**`ModuleNotFoundError: langchain_community.chat_models.vertexai`**
The patch in `venv/Lib/site-packages/ragas/llms/base.py` may have been overwritten by a pip upgrade. Re-apply:
```python
# lines 8-9 of ragas/llms/base.py — wrap with try/except:
try:
    from langchain_community.chat_models.vertexai import ChatVertexAI
except (ImportError, ModuleNotFoundError):
    class ChatVertexAI: pass
try:
    from langchain_community.llms import VertexAI
except (ImportError, ModuleNotFoundError):
    class VertexAI: pass
```

**Build datasets fails with "backend not reachable"**
Start all backends first (`start_all.bat`), then run `build_datasets.py`.

**Recharts not found**
```bat
node -e "require('child_process').execSync('npm install recharts --save',{cwd:'front-end',stdio:'inherit'})"
```

---

## Cost Estimate

Per full evaluation run (all 4 modules, 20 samples each, `gpt-4o-mini`):

| Step | Est. tokens | Est. cost |
|---|---|---|
| Dataset generation (references) | ~120k input, ~40k output | ~$0.04 |
| Ragas evaluation (judging) | ~200k input, ~30k output | ~$0.05 |
| **Total** | | **< $0.10 per run** |

Use `SAMPLE_LIMIT=5` for dev/testing to reduce cost further.
# Reviewed benchmarks in the Evaluation tab

The default **Reviewed benchmarks** workspace loads saved module outputs automatically.
Normal question asking, answering and saving stays in each module. **Saved output
evaluation** preserves the previous metric controls, including generation evaluation.

1. Create a named benchmark, choose the evaluation type, and select actual saved
   questions/tasks. Multiple outputs for the same normalized question pool their
   retrieval candidates. The first selected output is the frozen baseline.
2. Add current-index candidates for QA/Document Reference where useful. This adds
   real evidence, never relevance labels. Historical external results remain
   separately identified; PDFs are evidence, not judgments.
3. One reviewer grades each candidate (0-3), or prepares source-checked reference
   text for generation/extraction. Additional independent reviewers are optional.
   Incomplete drafts can be saved. Names are **self-declared**, not authenticated.
4. If additional reviewers are used, resolve differing grades/references and record the reason.
   Editing reviews or enlarging the pool invalidates prior resolutions/submissions.
5. Record corpus/chunking and pooling scope, then freeze a version. A frozen
   snapshot retains evidence, source outputs, individual reviews and resolutions.
   Later module syncs do not mutate it. Create the next draft to make changes.
6. Choose metrics and score the frozen outputs, or select matching saved outputs
   from another actual retrieval run. Unjudged top-five results block comparison;
   add them to a new draft and review. Runs never silently exclude questions.

Drafts, immutable versions and run records are stored in
`evaluation/benchmarks.sqlite` (SQLite, ignored by Git). Back up this file with
your experiment data. Export frozen versions using the UI for portable records.
Existing module datasets/results remain separate. This workflow calls no AI
judge and does not generate references or relevance judgments.

The current benchmark runner **scores saved outputs**; it does not launch new
retrieval algorithms. Run a changed configuration in its module, sync the saved
output, then select it for comparison. Recorded configurations are retained;
historical missing configurations are never inferred. Recall is relative to
known relevant items in the frozen judged pool, not exhaustive corpus recall.
Only compare the same benchmark version and question set. The current local
retrieval calculators use K=5.
# Cosine evaluation per question

Agentic Recall pools are collected by a separate persisted background queue.
Local-vector pools enumerate candidate documents from the Agentic source cache,
Legal QA document groups/PDFs and the Research document store. New runs record
local-store signatures; changed stores and historical backfills are labelled
partial snapshots. IK/web pools target up to 50 candidates, retaining the original
returned candidate IDs and text. Only permitted domains are read; failed sources
are recorded as unjudged. Readable text is deduplicated and frozen with timestamps
and a content version. Finite pools measure pool Recall, never entire-web Recall.

Pool collection uses bounded concurrent source reads and does not call answer
generation or an LLM judge. A pool failure is persisted as an error instead of a
zero score. Partial pool Recall is explicitly limited to readable evidence.
The same maximum-window cosine method and threshold are used for the original
top five and every pool document. Threshold changes reuse saved raw scores;
the pool and document embedding caches survive restarts. Pool snapshots live in
`agentic_ai/runtime/evaluation_evidence.sqlite` alongside the original evidence.
The original answer and top-five ranking are not replaced by evaluation results.

Agentic evaluation records actual readable candidate documents in
`agentic_ai/runtime/evaluation_evidence.sqlite` (compressed, content-addressed).
Workflow steps store ordered document IDs, route, source selection and measured
discovery/read latency. The evaluator uses the selected retrieval stage, or the
last available candidate stage when no source was selected; it never invents
chunk ranks by concatenating unrelated routes. Candidate-document relevance is
the maximum query cosine over overlapping 120-word windows. Local PDF input is
supplied evidence rather than an inferred ranked search. Legacy titles/URLs are
not passed to the cosine scorer.

Agentic cards additionally report execution-step completion, final source-access
success, requested-content structural check pass rate, blocked-workflow rate and
positive measured workflow duration. These are operational measurements, not
legal task success. Retrieval latency is not inferred from total duration or a
default zero. Missing text and timing remain unavailable. Context Recall accepts
supplied references and uses the same cached reference coverage mechanism as QA;
Recall/F1 still require a complete matching collection and remain unavailable for
open-web searches without one. Completed scores remain cached in the background.

Context Recall is now a reference-based cosine estimate. Supplied reference
answers are split into distinct sentence/newline statements (or use explicitly
supplied `reference_claims`). Source context is split into overlapping 120-word
windows with a 90-word stride. Each statement's maximum window similarity is
cached; the selected threshold determines covered/total statements. Changing a
reference or source context invalidates this cache. Missing references remain
unavailable; generated responses are never used as their own references. The
per-record UI exposes reference provenance, statement scores and source offsets.
Existing project references are unverified; auto-generated references retain
their original label. Cosine coverage does not detect every contradiction.

Comprehension now shows field-level extraction Precision/Recall/F1, Exact Match,
field presence and reference coverage. Summary shows reference ROUGE-L, Token F1
and reference coverage; the source judgment is not substituted for a reference
summary. Acquisition shows recorded download, coverage, cache, parsing, metadata
and indexing rates. Historical missing counters are not inferred. Agentic input
capture and coverage behavior are unchanged.

New Document Reference searches record a complete local collection snapshot
with the same returned text representation. This enables collection Recall
against the original local snapshot after index changes; unmatched external
results still have no enumerable complete retrieval universe. Historical
snapshots are not fabricated. Summary records the selected document context
actually passed to its prompt for new outputs.

Missing historical retrieval text is marked unavailable and excluded from all
retrieval metric averages. An empty list alone does not prove retrieval returned
zero results. New timed-retrieval events explicitly save `retrieval_recorded:
true`; an empty result from such an event is a genuine zero. The question list
separates unavailable records from its zero-score filter.

Collection passage embeddings are computed in batches of eight and persisted in
the `passage_vectors` SQLite table. Subsequent questions reuse these vectors and
compute collection cosine scores by matrix multiplication. Interrupted backfills
resume from saved batches, and background status reports passage progress. CPU
inference is limited to two PyTorch threads to leave capacity for API requests.

Collection Recall/F1: Legal QA uses every saved passage in
`Legal_QA/legal-qa-system/backend/cases_metadata.json`; Document Reference uses
the full local `rbackend/vector_metadata.json` collection, with the same saved
snippet-plus-summary representation returned by that module. Identical passage
texts count once. Every passage is compared with the query using the same MPNet
cosine scorer as the top five. Recall is the distinct relevant retrieved count
divided by all distinct relevant passages in this collection; F1 combines it
with Precision@5. These are cosine estimates, not independent relevance labels.

Collection score distributions are stored in SQLite with a model/query/content
snapshot key, so threshold changes need no embedding calls. The UI shows the
snapshot, collection size, relevant denominator and missing-data reasons. Saved
results outside the current collection are excluded from Recall/F1. This is an
evaluation against the current collection, not a reconstruction of an unknown
historical index. If no collection passages pass the threshold, Recall/F1 are
undefined. Modules without an enumerable complete local collection (including
open-web/Indian Kanoon searches) do not receive an invented denominator.

The Evaluation API automatically imports saved work at startup and checks for
new/changed records every 15 seconds after each background pass. Cosine scores
are saved in `results/cosine_cache.sqlite`, keyed by embedding model, question
and chunk content. Existing records are backfilled once; unchanged pairs are
reused across restarts and threshold changes. Only the background worker loads
the embedding model. The HTTP endpoint reads cached scores, marks outstanding
questions pending, and the UI polls for results without rerunning retrieval or
requesting a manual sync. Keep the Evaluation service running for automatic
processing. The first model load/backfill can take longer, while saved results
remain available throughout.

The operational endpoint now estimates relevance for each question's first five
saved chunks using normalized `sentence-transformers/all-mpnet-base-v2` embeddings.
It uses a locally cached model and makes no judge or paid API calls. The default
threshold is 0.50; it is exploratory, not a calibrated legal relevance standard.
Changing the threshold recalculates estimates without rerunning retrieval.

Each question retains its chunk IDs, rank, text, cosine similarity, labels and
scores in the response. Precision divides the estimated relevant count by five.
Hit rate checks for any estimated relevant chunk. nDCG uses the ideal ordering
of the same retrieved pool, so it does not measure missed relevant documents.
Overall scores are macro-averages of available per-question scores. Missing
question/chunk text is excluded with an explicit reason. Recorded empty lists
score zero. Recall, F1 and Context Recall remain unavailable without the necessary
reference pool/evidence; returned or used chunks are never substituted for it.

The embedding model applies its normal input length limit to long chunks.
First loading may be slower; subsequent query/chunk embeddings are cached in
memory. Historical scores are recalculated from saved records; source records
and reviewed benchmarks are preserved.

