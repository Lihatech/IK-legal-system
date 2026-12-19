"""Automatic relevance estimates, calculated per saved question."""
import math
from functools import lru_cache
from statistics import mean

MODEL = 'sentence-transformers/all-mpnet-base-v2'


class PendingScore(Exception):
    """The background worker has not scored this query/chunk pair yet."""


@lru_cache(maxsize=1)
def _model():
    from sentence_transformers import SentenceTransformer
    import torch
    # Leave CPU capacity for the API and the other running modules.
    torch.set_num_threads(min(2, torch.get_num_threads()))
    return SentenceTransformer(MODEL, local_files_only=True)


@lru_cache(maxsize=4096)
def _embedding(text):
    return _model().encode(text, normalize_embeddings=True).tolist()


def cosine(query, text):
    return max(-1.0, min(1.0, sum(a*b for a, b in zip(_embedding(query), _embedding(text)))))


def dcg(labels):
    return sum(value / math.log2(rank+2) for rank, value in enumerate(labels))


def calculate(samples, k=5, threshold=0.5, scorer=None, corpus_lookup=None, coverage_lookup=None):
    from operational_metrics import calculate as legacy
    if not 0 <= threshold <= 1:
        raise ValueError('Threshold must be between 0 and 1')
    result = legacy(samples, k)
    scorer = scorer or cosine
    rows, error = [], None
    for index, sample in enumerate(samples):
        contexts = sample.get('retrieved_contexts')
        ids = sample.get('retrieved_ids') or []
        if not isinstance(contexts, list) and not ids:
            continue
        query = str(sample.get('user_input') or sample.get('question') or '').strip()
        contexts = contexts[:k] if isinstance(contexts, list) else []
        row = {'id': str(sample.get('id', index)), 'question': query or 'Question not recorded', 'captured_at':sample.get('captured_at'), 'chunks': [], 'metrics': {}, 'status': 'unavailable'}
        recorded_empty = sample.get('retrieval_recorded') is True and not ids and not contexts
        if not contexts and not recorded_empty:
            row.update(reason_code='missing_retrieval_history',
                reason='Unavailable — missing retrieval history. No retrieved chunk text was saved; this record is excluded from retrieval score averages. Run the question again to capture retrieval evidence.')
        elif not query or (ids and not contexts) or any(not isinstance(text, str) or not text.strip() for text in contexts):
            row['reason'] = 'Question or chunk text is missing. Run this question again to capture the evidence.'
        else:
            try:
                for rank, text in enumerate(contexts):
                    score = float(scorer(query, text))
                    if not math.isfinite(score):
                        raise ValueError('Invalid cosine score')
                    row['chunks'].append({'id': str(ids[rank]) if rank < len(ids) else f'context_{rank}', 'rank': rank+1,
                        'text': text, 'similarity': score, 'relevant': score >= threshold})
                labels = [int(chunk['relevant']) for chunk in row['chunks']]
                ideal = dcg(sorted(labels, reverse=True))
                row.update(status='scored', returned_count=len(labels), relevant_count=sum(labels))
                row['metrics'] = {'precision_at_5': sum(labels)/k, 'hit_rate_at_5': float(any(labels)),
                    'dcg_at_5': dcg(labels), 'ndcg_at_5': dcg(labels)/ideal if ideal else 0.0,
                    'context_precision': sum(labels)/len(labels) if labels else 0.0}
                row['recall_reason'] = 'A complete matching local collection is not available for this module.'
                if corpus_lookup:
                    universe = corpus_lookup(query, contexts, sample)
                    row['corpus'] = {key: value for key, value in universe.items() if key != 'scores'}
                    row['recall_reason'] = universe.get('reason', '')
                    if universe.get('scores') is not None:
                        from retrieval_corpus import text_id
                        relevant_ids = {key for key, score in universe['scores'].items() if score >= threshold}
                        retrieved_relevant = set(map(text_id, contexts)) & relevant_ids
                        row['corpus'].update(total_relevant=len(relevant_ids), relevant_retrieved=len(retrieved_relevant))
                        if relevant_ids:
                            recall = len(retrieved_relevant) / len(relevant_ids)
                            precision = row['metrics']['precision_at_5']
                            row['metrics'].update(recall_at_5=recall,
                                f1_at_5=2*precision*recall/(precision+recall) if precision+recall else 0.0)
                        else:
                            row['recall_reason'] = 'No passages in this collection pass the selected threshold; Recall is undefined.'
            except PendingScore:
                row.update(status='pending', reason='Waiting for automatic background scoring.', chunks=[])
            except Exception as exc:
                error = f'Embedding scoring unavailable ({type(exc).__name__}). Install sentence-transformers and cache {MODEL} locally.'
                row.update(status='unavailable', reason=error, chunks=[], metrics={})
        if coverage_lookup:
            coverage = coverage_lookup(sample)
            row['context_coverage'] = coverage
            if coverage.get('value') is not None:
                row['metrics']['context_recall'] = coverage['value']
            else:
                row.setdefault('metric_reasons', {})['context_recall'] = coverage.get('reason', '')
        rows.append(row)
    descriptions = {
        'precision_at_5': ('Estimated relevant chunks divided by K.', 'relevant / K'),
        'hit_rate_at_5': ('Questions with at least one chunk above the cosine threshold.', '1 if relevant > 0, else 0'),
        'dcg_at_5': ('Discounted gains using cosine-threshold binary relevance.', 'sum(rel_i / log2(i + 1))'),
        'ndcg_at_5': ('Estimated ranking quality within the retrieved pool; unseen chunks are excluded.', 'DCG / DCG(sorted retrieved labels)'),
        'context_precision': ('Estimated relevant share of returned context.', 'relevant / returned'),
        'recall_at_5': ('Cosine-estimated recall against the complete matching local collection. Rows without a matching collection are excluded.', 'unique relevant retrieved / all unique relevant in collection'),
        'f1_at_5': ('Harmonic mean of cosine-estimated Precision and collection Recall.', '2PR / (P + R)'),
        'context_recall': ('Cosine-estimated coverage of supplied reference statements by recorded context. Reference provenance is shown per question.', 'covered reference statements / total reference statements'),
    }
    for metric in result['metrics']:
        key = metric['id']
        if key not in descriptions:
            continue
        values = [row['metrics'][key] for row in rows if key in row['metrics']]
        metric.update(value=mean(values) if values else None, valid_samples=len(values),
            description=descriptions[key][0], formula=descriptions[key][1],
            actual_calculation=f'Sum of question scores {sum(values):.4f} / {len(values)} scored questions = {mean(values):.4f}' if values else descriptions[key][0])
    result.update(questions=rows, samples=len(rows), scored_samples=sum(row['status']=='scored' for row in rows),
        unavailable_samples=sum(row['status']=='unavailable' for row in rows),
        threshold=threshold, embedding_model=MODEL, error=error,
        method='Cosine-threshold relevance estimates; macro-average of scored questions.')
    return result
