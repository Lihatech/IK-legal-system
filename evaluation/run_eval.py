"""
evaluation/run_eval.py
──────────────────────
Phase 3: Run Ragas metrics on saved datasets and persist results.

Run:
    python evaluation/run_eval.py [--module all|legal_qa|research|summary|comprehension]

Reads  evaluation/datasets/<module>.json
Writes evaluation/results/<module>.json

Ragas version: 0.2.15 (pinned)
Note: langchain_community.chat_models.vertexai was dropped in langchain-community>=0.3.
      A patch in venv/Lib/site-packages/ragas/llms/base.py provides stub classes.
"""
from __future__ import annotations
import argparse
import hashlib
import math
import uuid
import json
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# ── path setup ───────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).resolve().parent))
from benchmark_integrity import audit_dataset, digest
from config import (
    OPENAI_API_KEY, JUDGE_MODEL, EMBED_MODEL,
    SAMPLE_LIMIT, MAX_WORKERS, DATASET_DIR, RESULT_DIR, RAGAS_VERSION,
)

# ── Ragas imports ────────────────────────────────────────────
# We inspect the actual available symbols at runtime to handle version differences
import ragas
from ragas import evaluate
from ragas.dataset_schema import SingleTurnSample, EvaluationDataset
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

print(f"[OK] ragas {ragas.__version__} imported")

# Import metrics with fallbacks
def _safe_import(module_path: str, name: str):
    try:
        mod = __import__(module_path, fromlist=[name])
        return getattr(mod, name)
    except (ImportError, AttributeError):
        return None

Faithfulness = _safe_import("ragas.metrics", "Faithfulness")
ResponseRelevancy = _safe_import("ragas.metrics", "ResponseRelevancy")
LLMContextPrecisionWithReference = _safe_import("ragas.metrics", "LLMContextPrecisionWithReference")
ContextRecall = _safe_import("ragas.metrics", "ContextRecall")
FactualCorrectness = _safe_import("ragas.metrics", "FactualCorrectness")
SemanticSimilarity = _safe_import("ragas.metrics", "SemanticSimilarity")
ContextEntityRecall = _safe_import("ragas.metrics", "ContextEntityRecall")
AspectCritic = _safe_import("ragas.metrics", "AspectCritic")
# SummarizationScore is absent in 0.2.x — substituted with Faithfulness + ResponseRelevancy

RUN_TIMESTAMP = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
LOW_SCORE_THRESHOLD = 0.6
SELECTED_METRICS: set[str] | None = None
TARGET_SAMPLE_IDS: set[str] | None = None
EVALUATION_TARGET = "benchmark"
REQUEST_FINGERPRINT = ""
PROGRESS_DIR = RESULT_DIR / "_progress"
PROGRESS_DIR.mkdir(exist_ok=True)


def _wants(metric_name: str) -> bool:
    """Return True when the caller requested this metric (or all metrics)."""
    return SELECTED_METRICS is None or metric_name in SELECTED_METRICS


def _select_samples(samples: list[dict]) -> list[dict]:
    if not TARGET_SAMPLE_IDS:
        return samples
    selected = [sample for index, sample in enumerate(samples) if str(sample.get("id", index)) in TARGET_SAMPLE_IDS]
    if not selected:
        raise ValueError("The selected evaluation sample was not found in the current dataset.")
    return selected


def _write_progress(module: str, **updates) -> None:
    path = PROGRESS_DIR / f"{module}.json"
    current = {}
    if path.exists():
        try:
            current = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            current = {}
    current.update(updates)
    current["updated_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


from ragas.llms import LangchainLLMWrapper
from ragas.embeddings import LangchainEmbeddingsWrapper

def _make_llm():
    return LangchainLLMWrapper(ChatOpenAI(model=JUDGE_MODEL, api_key=OPENAI_API_KEY, temperature=0.0))


def _make_embeddings():
    return LangchainEmbeddingsWrapper(OpenAIEmbeddings(model=EMBED_MODEL, api_key=OPENAI_API_KEY))


def _build_dataset(samples: list[dict]) -> EvaluationDataset:
    """Convert our JSON samples to a Ragas EvaluationDataset."""
    rows = []
    for s in samples:
        rows.append(SingleTurnSample(
            user_input=s.get("user_input", ""),
            response=s.get("response", ""),
            retrieved_contexts=s.get("retrieved_contexts", []),
            reference=s.get("reference", ""),
        ))
    return EvaluationDataset(samples=rows)


def _mean_of_nullables(values: list) -> Optional[float]:
    valid = [v for v in values if v is not None and not (isinstance(v, float) and v != v)]
    if not valid:
        return None
    return round(sum(valid) / len(valid), 4)


def _result_column(frame, metric):
    """Ragas 0.2.15 adds a mode suffix to FactualCorrectness results."""
    key = metric.name
    if key in frame.columns:
        return frame[key].tolist()
    mode = getattr(metric, 'mode', None)
    qualified = f'{key}(mode={mode})'
    if mode is not None and qualified in frame.columns:
        return frame[qualified].tolist()
    raise ValueError(f"Evaluator result missing '{key}'; returned columns: {list(frame.columns)}")


def _run_metrics(module: str, dataset: EvaluationDataset, metrics: list, notes: list[str]) -> dict:
    """Run ragas evaluate; return dict of {metric_name: list[float|None]}."""
    if not metrics:
        return {}
    valid_metrics = [m for m in metrics if m is not None]
    if not valid_metrics:
        return {}

    llm = _make_llm()
    embeddings = _make_embeddings()

    # Inject LLM / embeddings into metrics that need them
    for m in valid_metrics:
        if hasattr(m, "llm"):
            m.llm = llm
        if hasattr(m, "embeddings"):
            m.embeddings = embeddings

    scores_by_metric: dict[str, list] = {}
    completed: list[str] = []
    failed: list[str] = []
    names = [m.name if hasattr(m, "name") else type(m).__name__.lower() for m in valid_metrics]
    _write_progress(module, status="running", phase="metrics", metrics=names, completed=[], failed=[], current_metric=None, total=len(names))
    for index, metric in enumerate(valid_metrics, start=1):
        key = metric.name if hasattr(metric, "name") else type(metric).__name__.lower()
        _write_progress(module, current_metric=key, current_index=index, completed=completed, failed=failed)
        try:
            result = evaluate(dataset=dataset, metrics=[metric], llm=llm, embeddings=embeddings, raise_exceptions=True)
            col_values = _result_column(result.to_pandas(), metric)
            scores_by_metric[key] = [round(float(v), 4) if v is not None and math.isfinite(float(v)) else None for v in col_values]
            if not any(value is not None for value in scores_by_metric[key]):
                raise ValueError('Evaluator returned no valid scores. Check model response and required input fields.')
            completed.append(key)
        except Exception as error:
            failed.append(key)
            scores_by_metric[key] = [None] * len(dataset.samples)
            notes.append(f"Metric '{key}' failed: {error}")
            traceback.print_exc()
        _write_progress(module, completed=completed, failed=failed)
    _write_progress(module, phase="saving", current_metric=None, completed=completed, failed=failed)
    return scores_by_metric


def _attach_scores(samples: list[dict], scores_by_metric: dict[str, list]) -> list[dict]:
    """Attach per-sample scores and set flag."""
    for i, sample in enumerate(samples):
        sample['scores'] = {}
        for metric_name, values in scores_by_metric.items():
            if i < len(values):
                sample["scores"][metric_name] = values[i]

        valid_scores = [v for v in sample["scores"].values() if v is not None]
        mean_score = _mean_of_nullables(valid_scores)
        sample["flag"] = "unscored" if mean_score is None else "low" if mean_score < LOW_SCORE_THRESHOLD else "moderate" if mean_score < 0.85 else "ok"
    return samples


def _aggregate(samples: list[dict]) -> dict:
    """Compute aggregate mean per metric across all samples."""
    agg = {}
    all_metrics = set()
    for s in samples:
        all_metrics.update(s.get("scores", {}).keys())
    for metric in all_metrics:
        vals = [s["scores"].get(metric) for s in samples]
        agg[metric] = _mean_of_nullables(vals)
    return agg


def _save_result(module: str, metadata: dict, aggregate: dict, samples: list, notes: list):
    path = RESULT_DIR / f"{module}.json"
    run_id = uuid.uuid4().hex
    metadata['run_id'] = run_id
    metadata['n_samples'] = len(samples)
    metadata['evaluator_version'] = 'benchmark-v2'
    metadata['dataset_version'] = digest([{key: value for key, value in sample.items() if key not in ('scores', 'flag')} for sample in samples])
    metadata['valid_sample_counts'] = {name: sum(sample.get('scores', {}).get(name) is not None for sample in samples) for name in aggregate}
    metadata['per_field_metrics'] = {
        field: {name: _mean_of_nullables([sample.get('scores', {}).get(name) for sample in samples if sample.get('field') == field]) for name in aggregate}
        for field in sorted({sample['field'] for sample in samples if sample.get('field')})
    }
    metadata['metric_failures'] = [note for note in notes if 'failed:' in note]
    metadata["evaluation_target"] = EVALUATION_TARGET
    metadata["request_fingerprint"] = REQUEST_FINGERPRINT
    metadata["target_sample_ids"] = sorted(TARGET_SAMPLE_IDS or [])
    payload = {
        "module": module,
        "metadata": metadata,
        "aggregate": aggregate,
        "samples": samples,
        "notes": notes,
    }
    history = RESULT_DIR / 'runs' / module
    history.mkdir(parents=True, exist_ok=True)
    if path.exists():
        previous = path.read_bytes()
        legacy_path = history / f'prior_{hashlib.sha256(previous).hexdigest()[:16]}.json'
        if not legacy_path.exists():
            legacy_path.write_bytes(previous)
    with open(history / f'{run_id}.json', 'x', encoding='utf-8') as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf-8')
    temporary.replace(path)
    progress = json.loads((PROGRESS_DIR / f"{module}.json").read_text(encoding="utf-8")) if (PROGRESS_DIR / f"{module}.json").exists() else {}
    _write_progress(module, status="done", phase="complete", current_metric=None, completed=progress.get("completed", []), failed=progress.get("failed", []))
    print(f"  [saved] Results saved: {path}")


def _load_dataset(module: str) -> Optional[dict]:
    path = DATASET_DIR / f"{module}.json"
    if not path.exists():
        print(f"  [error] Dataset not found: {path}")
        print(f"     Run: python evaluation/build_datasets.py --module {module}")
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ─────────────────────────────────────────────
# Per-module evaluation
# ─────────────────────────────────────────────

def eval_legal_qa():
    print("\n-- Evaluating legal_qa --")
    raw = _load_dataset("legal_qa")
    if not raw:
        return

    samples = _select_samples(raw["samples"])
    notes = [
        "Scores use auto-generated references and an LLM judge; treat as indicative, not ground truth.",
        "cites_page_numbers AspectCritic may score low for EXTERNAL mode answers (no page refs in source).",
    ]

    # Build metrics
    metrics = []
    metric_names_used = []

    if Faithfulness and _wants("faithfulness"):
        metrics.append(Faithfulness())
        metric_names_used.append("faithfulness")
    if ResponseRelevancy and _wants("response_relevancy"):
        metrics.append(ResponseRelevancy())
        metric_names_used.append("response_relevancy")
    if LLMContextPrecisionWithReference and _wants("llm_context_precision_with_reference"):
        metrics.append(LLMContextPrecisionWithReference())
        metric_names_used.append("llm_context_precision_with_reference")
    if ContextRecall and _wants("context_recall"):
        metrics.append(ContextRecall())
        metric_names_used.append("context_recall")
    if FactualCorrectness and _wants("factual_correctness"):
        metrics.append(FactualCorrectness())
        metric_names_used.append("factual_correctness")

    # Custom AspectCritic
    if AspectCritic and _wants("cites_page_numbers"):
        cites_pages = AspectCritic(
            name="cites_page_numbers",
            definition="Does the response cite specific page numbers that appear in the provided context? Answer true only if it does.",
            llm=_make_llm(),
        )
        metrics.append(cites_pages)
        metric_names_used.append("cites_page_numbers")

    null_count = sum(1 for m in metrics if m is None)
    if null_count:
        notes.append(f"{null_count} metric(s) unavailable in this Ragas version and were skipped.")
        metrics = [m for m in metrics if m is not None]

    print(f"  Metrics: {metric_names_used}")
    est_calls = len(samples) * len(metrics)
    print(f"  Estimated LLM calls: ~{est_calls}")

    dataset = _build_dataset(samples)
    scores_by_metric = _run_metrics("legal_qa", dataset, metrics, notes)
    samples = _attach_scores(samples, scores_by_metric)
    aggregate = _aggregate(samples)

    metadata = {
        **raw["metadata"],
        "run_timestamp": RUN_TIMESTAMP,
        "metrics_used": metric_names_used,
        "reference_type": "auto_generated",
        "ragas_version": RAGAS_VERSION,
        "judge_model": JUDGE_MODEL,
    }
    _save_result("legal_qa", metadata, aggregate, samples, notes)
    print(f"  Aggregate: {aggregate}")


def eval_research():
    print("\n-- Evaluating research --")
    raw = _load_dataset("research")
    if not raw:
        return

    samples = _select_samples(raw["samples"])
    notes = [
        "Scores use auto-generated references and an LLM judge; treat as indicative, not ground truth.",
        "Retrieved contexts are snippets from search results; quality depends on backend availability.",
    ]

    metrics = []
    metric_names_used = []

    if LLMContextPrecisionWithReference and _wants("llm_context_precision_with_reference"):
        metrics.append(LLMContextPrecisionWithReference())
        metric_names_used.append("llm_context_precision_with_reference")
    if ContextRecall and _wants("context_recall"):
        metrics.append(ContextRecall())
        metric_names_used.append("context_recall")
    if ContextEntityRecall and _wants("context_entity_recall"):
        metrics.append(ContextEntityRecall())
        metric_names_used.append("context_entity_recall")

    null_count = sum(1 for m in metrics if m is None)
    if null_count:
        notes.append(f"{null_count} metric(s) unavailable and skipped.")
        metrics = [m for m in metrics if m is not None]

    print(f"  Metrics: {metric_names_used}")
    print(f"  Estimated LLM calls: ~{len(samples) * len(metrics)}")

    dataset = _build_dataset(samples)
    scores_by_metric = _run_metrics("research", dataset, metrics, notes)
    samples = _attach_scores(samples, scores_by_metric)
    aggregate = _aggregate(samples)

    metadata = {
        **raw["metadata"],
        "run_timestamp": RUN_TIMESTAMP,
        "metrics_used": metric_names_used,
        "reference_type": "auto_generated",
        "ragas_version": RAGAS_VERSION,
        "judge_model": JUDGE_MODEL,
    }
    _save_result("research", metadata, aggregate, samples, notes)
    print(f"  Aggregate: {aggregate}")


def eval_summary():
    print("\n-- Evaluating summary --")
    raw = _load_dataset("summary")
    if not raw:
        return

    samples = _select_samples(raw["samples"])
    notes = [
        "Scores use auto-generated references and an LLM judge; treat as indicative, not ground truth.",
        "SummarizationScore is not available in Ragas 0.2.x; substituted with Faithfulness + ResponseRelevancy.",
        "Marathi-language summaries are not evaluated (English only in this run).",
    ]

    metrics = []
    metric_names_used = []

    # SummarizationScore substitution
    if Faithfulness and _wants("faithfulness"):
        metrics.append(Faithfulness())
        metric_names_used.append("faithfulness")
        notes.append("faithfulness used as SummarizationScore substitute (factual grounding).")
    if ResponseRelevancy and _wants("response_relevancy"):
        metrics.append(ResponseRelevancy())
        metric_names_used.append("response_relevancy")

    # Custom AspectCritics for summary
    if AspectCritic and (_wants("covers_core_elements") or _wants("no_invented_details")):
        covers_core = AspectCritic(
            name="covers_core_elements",
            definition="Does the summary cover the facts, the legal issues and the final decision of the case?",
            llm=_make_llm(),
        )
        no_invented = AspectCritic(
            name="no_invented_details",
            definition="Does the summary avoid parties, sections, dates or facts not present in the source? Answer true means no invented details.",
            llm=_make_llm(),
        )
        if _wants("covers_core_elements"):
            metrics.append(covers_core)
            metric_names_used.append("covers_core_elements")
        if _wants("no_invented_details"):
            metrics.append(no_invented)
            metric_names_used.append("no_invented_details")

    null_count = sum(1 for m in metrics if m is None)
    if null_count:
        notes.append(f"{null_count} metric(s) unavailable and skipped.")
        metrics = [m for m in metrics if m is not None]

    print(f"  Metrics: {metric_names_used}")
    print(f"  Estimated LLM calls: ~{len(samples) * len(metrics)}")

    dataset = _build_dataset(samples)
    scores_by_metric = _run_metrics("summary", dataset, metrics, notes)
    samples = _attach_scores(samples, scores_by_metric)
    aggregate = _aggregate(samples)

    metadata = {
        **raw["metadata"],
        "run_timestamp": RUN_TIMESTAMP,
        "metrics_used": metric_names_used,
        "reference_type": "auto_generated",
        "ragas_version": RAGAS_VERSION,
        "judge_model": JUDGE_MODEL,
    }
    _save_result("summary", metadata, aggregate, samples, notes)
    print(f"  Aggregate: {aggregate}")


def eval_comprehension():
    print("\n-- Evaluating comprehension --")
    raw = _load_dataset("comprehension")
    if not raw:
        return

    samples = _select_samples(raw["samples"])
    integrity = audit_dataset({**raw, 'samples': samples})
    if not integrity['valid']:
        raise ValueError(f"Benchmark source alignment is unverified for {len(integrity['rejected'])} samples. Rebuild the comprehension dataset using exact source files before scoring.")
    notes = [
        "Scores use auto-generated references and an LLM judge; treat as indicative, not ground truth.",
        "SemanticSimilarity uses OpenAI text-embedding-3-small (same as Research backend).",
        "Per-field and per-judgment aggregates computed from sample metadata.",
    ]

    metrics = []
    metric_names_used = []

    if Faithfulness and _wants("faithfulness"):
        metrics.append(Faithfulness())
        metric_names_used.append("faithfulness")
    if FactualCorrectness and _wants("factual_correctness"):
        metrics.append(FactualCorrectness())
        metric_names_used.append("factual_correctness")
    if SemanticSimilarity and _wants("semantic_similarity"):
        sem_sim = SemanticSimilarity(embeddings=_make_embeddings())
        metrics.append(sem_sim)
        metric_names_used.append("semantic_similarity")
    if AspectCritic and _wants("field_is_complete"):
        field_complete = AspectCritic(
            name="field_is_complete",
            definition="Does the response fully capture this field from the judgment without omitting key points?",
            llm=_make_llm(),
        )
        metrics.append(field_complete)
        metric_names_used.append("field_is_complete")

    null_count = sum(1 for m in metrics if m is None)
    if null_count:
        notes.append(f"{null_count} metric(s) unavailable and skipped.")
        metrics = [m for m in metrics if m is not None]

    print(f"  Metrics: {metric_names_used}")
    print(f"  Estimated LLM calls: ~{len(samples) * len(metrics)}")

    dataset = _build_dataset(samples)
    scores_by_metric = _run_metrics("comprehension", dataset, metrics, notes)
    from extraction_metrics import METRICS as extraction_names, compare
    for name in extraction_names:
        if not _wants(name):
            continue
        _write_progress("comprehension", status="running", phase="metrics", current_metric=name)
        values = []
        for sample in samples:
            try:
                values.append(round(compare(sample.get("response", ""), sample.get("reference"), sample.get('field', ''))[name], 4))
            except ValueError:
                values.append(None)
        scores_by_metric[name] = values
        metric_names_used.append(name)
    notes.append("Extraction scoring: Date, Bench / Court and Case Title & Citation use normalized whole-field matches; structured lists/dicts compare atomic values; narrative fields use lexical overlap. These scores do not establish factual correctness.")
    _write_progress("comprehension", phase="saving", current_metric=None, metrics=metric_names_used, total=len(metric_names_used), completed=[name for name in metric_names_used if any(v is not None for v in scores_by_metric.get(name, []))], failed=[name for name in metric_names_used if not any(v is not None for v in scores_by_metric.get(name, []))])
    samples = _attach_scores(samples, scores_by_metric)
    aggregate = _aggregate(samples)

    # Build per-field aggregate
    field_agg: dict[str, dict] = {}
    for s in samples:
        field = s.get("field", "unknown")
        if field not in field_agg:
            field_agg[field] = []
        valid_scores = [v for v in s.get("scores", {}).values() if v is not None]
        if valid_scores:
            field_agg[field].append(sum(valid_scores) / len(valid_scores))

    field_means = {f: (_mean_of_nullables(vals) if vals else None) for f, vals in field_agg.items()}

    metadata = {
        **raw["metadata"],
        "run_timestamp": RUN_TIMESTAMP,
        "metrics_used": metric_names_used,
        "reference_type": "auto_generated",
        "ragas_version": RAGAS_VERSION,
        "judge_model": JUDGE_MODEL,
        "per_field_aggregate": field_means,
    }
    _save_result("comprehension", metadata, aggregate, samples, notes)
    print(f"  Aggregate: {aggregate}")
    print(f"  Per-field: {field_means}")


# ─────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────

def main():
    global SELECTED_METRICS, TARGET_SAMPLE_IDS, EVALUATION_TARGET, REQUEST_FINGERPRINT
    parser = argparse.ArgumentParser(description="Run Ragas evaluation")
    parser.add_argument(
        "--module",
        default="all",
        choices=["all", "legal_qa", "research", "summary", "comprehension"],
    )
    parser.add_argument(
        "--metrics",
        default="",
        help="Optional comma-separated metric names. Omit to run every metric for the module.",
    )
    parser.add_argument("--target", choices=["current", "saved", "benchmark"], default="benchmark")
    parser.add_argument("--sample-ids", default="", help="Optional comma-separated dataset sample IDs.")
    parser.add_argument("--request-fingerprint", default="")
    args = parser.parse_args()
    SELECTED_METRICS = {m.strip() for m in args.metrics.split(",") if m.strip()} or None
    TARGET_SAMPLE_IDS = {item.strip() for item in args.sample_ids.split(",") if item.strip()} or None
    EVALUATION_TARGET = args.target
    REQUEST_FINGERPRINT = args.request_fingerprint

    from extraction_metrics import METRICS as local_extraction_metrics
    local_only = args.module == "comprehension" and SELECTED_METRICS and SELECTED_METRICS <= set(local_extraction_metrics)
    if not OPENAI_API_KEY and not local_only:
        print("[error] OPENAI_API_KEY not set.")
        sys.exit(1)

    mods = (
        ["legal_qa", "research", "summary", "comprehension"]
        if args.module == "all"
        else [args.module]
    )

    had_errors = False
    for mod in mods:
        try:
            if mod == "legal_qa":
                eval_legal_qa()
            elif mod == "research":
                eval_research()
            elif mod == "summary":
                eval_summary()
            elif mod == "comprehension":
                eval_comprehension()
        except Exception as e:
            had_errors = True
            _write_progress(mod, status="error", phase="failed", current_metric=None, error=str(e))
            print(f"  [error] Evaluation failed for {mod}: {e}")
            traceback.print_exc()

    if had_errors:
        sys.exit(1)
    print("\n[done] Evaluation complete.")


if __name__ == "__main__":
    main()
