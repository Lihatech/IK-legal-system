"""Automatic, self-labelled operational retrieval measurements.

These measurements intentionally describe pipeline behaviour, not independently
judged legal relevance. A returned chunk is treated as internally relevant and,
when available, ``used_chunk_ids`` records the subset cited/selected by generation.
"""
from __future__ import annotations

import math
from statistics import mean


K = 5


def _ranked_ids(sample):
    ids = sample.get("retrieved_ids")
    if isinstance(ids, list):
        return [str(item) for item in ids if item is not None]
    contexts = sample.get("retrieved_contexts")
    if isinstance(contexts, list):
        return [f"context_{index}" for index, value in enumerate(contexts) if str(value or "").strip()]
    return []


def _used_ids(sample, ranked):
    used = sample.get("used_chunk_ids")
    if isinstance(used, list):
        known = set(ranked)
        return {str(item) for item in used if str(item) in known}, "recorded"
    return set(ranked), "retrieved_as_used"


def _dcg(relevance):
    return sum((2 ** grade - 1) / math.log2(index + 1) for index, grade in enumerate(relevance, 1))


def calculate(samples, k=K):
    rows = []
    latencies = []
    fallback_count = 0
    for sample in samples:
        ranked = _ranked_ids(sample)[:k]
        if not ranked:
            continue
        used, provenance = _used_ids(sample, ranked)
        if provenance == "retrieved_as_used":
            fallback_count += 1
        returned = len(ranked)
        used_count = sum(item in used for item in ranked)
        precision = returned / k
        recall = used_count / returned if returned else 0.0
        relevance = [1 if item in used else 0 for item in ranked]
        ideal = _dcg([1] * k)
        latency = sample.get("retrieval_latency_ms")
        if not isinstance(latency, (int, float)):
            latency = sample.get("latency_ms")
        if isinstance(latency, (int, float)) and math.isfinite(latency) and latency >= 0:
            latencies.append(float(latency))
        rows.append({
            "returned_count": returned,
            "used_count": used_count,
            "precision_at_5": precision,
            "recall_at_5": recall,
            "f1_at_5": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
            "hit_rate_at_5": float(returned > 0),
            "dcg_at_5": _dcg(relevance),
            "ndcg_at_5": _dcg(relevance) / ideal if ideal else 0.0,
            "context_precision": used_count / returned if returned else 0.0,
            "context_recall": used_count / k,
        })

    definitions = [
        ("precision_at_5", "Precision@5", "Returned chunks divided by K (5).", "R / K", "ratio"),
        ("recall_at_5", "Recall@5", "Internally used chunks divided by returned chunks.", "U / R", "ratio"),
        ("f1_at_5", "F1@5", "Harmonic mean of operational Precision and Recall.", "2PR / (P + R)", "ratio"),
        ("hit_rate_at_5", "Hit Rate@5", "Runs that returned at least one chunk.", "1 when R > 0", "ratio"),
        ("dcg_at_5", "DCG@5", "Discounted gain of internally used chunks by rank.", "sum((2^rel - 1) / log2(i + 1))", "number"),
        ("ndcg_at_5", "nDCG@5", "Operational DCG compared with five used chunks in ideal order.", "DCG / IDCG", "ratio"),
        ("context_precision", "Context Precision", "Internally used chunks divided by returned chunks.", "U / R", "ratio"),
        ("context_recall", "Context Recall", "Internally used chunks divided by K (5).", "U / K", "ratio"),
    ]
    run_count = len(rows)
    total_returned = sum(row["returned_count"] for row in rows)
    total_used = sum(row["used_count"] for row in rows)

    def actual(metric_id, value):
        if value is None:
            return "No recorded retrieval runs are available for this calculation."
        score_sum = sum(row[metric_id] for row in rows)
        if metric_id == "precision_at_5":
            return f"{total_returned} returned chunks / ({k} K x {run_count} runs) = {value:.4f}"
        if metric_id in ("recall_at_5", "context_precision"):
            return f"sum(U/R) {score_sum:.4f} / {run_count} runs = {value:.4f}"
        if metric_id == "f1_at_5":
            return f"sum(per-run F1) {score_sum:.4f} / {run_count} runs = {value:.4f}"
        if metric_id == "hit_rate_at_5":
            return f"{int(score_sum)} non-empty runs / {run_count} runs = {value:.4f}"
        if metric_id == "dcg_at_5":
            return f"sum(per-run DCG) {score_sum:.4f} / {run_count} runs = {value:.4f}"
        if metric_id == "ndcg_at_5":
            return f"sum(per-run nDCG) {score_sum:.4f} / {run_count} runs = {value:.4f}"
        if metric_id == "context_recall":
            return f"{total_used} used chunks / ({k} K x {run_count} runs) = {value:.4f}"
        return f"{value:.4f}"

    metrics = [{
        "id": metric_id,
        "label": label,
        "value": (value := mean(row[metric_id] for row in rows) if rows else None),
        "unit": unit,
        "description": description,
        "formula": formula,
        "actual_calculation": actual(metric_id, value),
    } for metric_id, label, description, formula, unit in definitions]
    latency_total = sum(latencies)
    latency_value = mean(latencies) if latencies else None
    throughput_value = (len(latencies) * 1000 / latency_total) if latencies and latency_total > 0 else None
    metrics.extend([
        {"id": "retrieval_latency", "label": "Retrieval Latency", "value": latency_value,
         "unit": "ms", "description": "Mean recorded retrieval duration.", "formula": "sum(duration) / runs",
         "actual_calculation": f"{latency_total:.2f} ms / {len(latencies)} timed runs = {latency_value:.2f} ms" if latencies else "No recorded retrieval timing is available."},
        {"id": "retrieval_throughput", "label": "Retrieval Throughput",
         "value": throughput_value,
         "unit": "qps", "description": "Recorded retrieval operations completed per second of retrieval time.",
         "formula": "runs / total retrieval seconds",
         "actual_calculation": f"{len(latencies)} timed runs / {latency_total / 1000:.4f} seconds = {throughput_value:.4f} QPS" if throughput_value is not None else "No recorded retrieval timing is available."},
    ])
    return {
        "k": k,
        "samples": len(rows),
        "total_records": len(samples),
        "latency_samples": len(latencies),
        "self_labelled_samples": fallback_count,
        "metrics": metrics,
        "method": "Operational self-labelled retrieval. Returned chunks are treated as relevant; used_chunk_ids are used when recorded.",
    }
