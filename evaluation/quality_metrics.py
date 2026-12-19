"""Reproducible retrieval and generation metrics. No model/API calls."""
import math
import re
import unicodedata
from collections import Counter

RETRIEVAL = ('precision_at_5', 'recall_at_5', 'f1_at_5', 'mrr_at_5', 'hit_rate_at_5', 'ndcg_at_5', 'map_at_5')
GENERATION = ('exact_match', 'token_precision', 'token_recall', 'token_f1', 'bleu', 'rouge_l')
PERFORMANCE = ('mean_retrieval_latency_ms', 'p95_retrieval_latency_ms')
ACQUISITION = ('retrieval_success_rate', 'document_coverage', 'duplicate_rate', 'parsing_success', 'metadata_completeness')
WORKFLOW = ('execution_completion_rate',)
LOCAL_METRICS = RETRIEVAL + GENERATION + PERFORMANCE + ACQUISITION + WORKFLOW


def normalize(text):
    return ' '.join(unicodedata.normalize('NFKC', str(text)).casefold().split())


def tokens(text):
    return re.findall(r'\w+|[^\w\s]', normalize(text))


def validate_retrieval(sample, metrics=RETRIEVAL):
    ids = sample.get('retrieved_ids')
    labels = sample.get('relevance_labels')
    if not isinstance(ids, list) or not all(isinstance(item, str) and item for item in ids):
        raise ValueError('Provide ranked retrieved_ids as a list of non-empty strings.')
    if len(ids) != len(set(ids)):
        raise ValueError('Retrieved IDs must be unique to avoid duplicate relevance credit.')
    if not isinstance(labels, dict) or not labels:
        raise ValueError('Provide relevance_labels for the judged candidate pool, including relevant items not retrieved.')
    if any(not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0 or value > 3 for value in labels.values()):
        raise ValueError('Relevance grades must be finite numbers between 0 and 3.')
    if any(item not in labels for item in ids[:5]):
        raise ValueError('All top-five retrieved IDs need explicit relevance labels; unjudged is not irrelevant.')
    pool_metrics = {'recall_at_5', 'f1_at_5', 'map_at_5', 'ndcg_at_5'}
    if set(metrics) & pool_metrics and not sample.get('judgments_complete'):
        raise ValueError('Confirm judgments_complete for the evaluation candidate pool before calculating recall, MAP and nDCG.')
    if set(metrics) & {'recall_at_5', 'f1_at_5', 'map_at_5'} and not any(value >= 2 for value in labels.values()):
        raise ValueError('The judged pool must contain at least one relevant item (grade >= 2).')


def retrieval(sample, k=5, metrics=RETRIEVAL):
    validate_retrieval(sample, metrics)
    labels = sample['relevance_labels']
    ranked = sample['retrieved_ids'][:k]
    relevant = {key for key, grade in labels.items() if grade >= 2}
    hits = [int(item in relevant) for item in ranked]
    n = sum(hits)
    p, r = n / k, n / len(relevant) if relevant else 0.
    first = next((index for index, hit in enumerate(hits, 1) if hit), None)
    ap = sum(sum(hits[:index]) / index for index, hit in enumerate(hits, 1) if hit) / len(relevant) if relevant else 0.
    dcg = lambda grades: sum((2 ** grade - 1) / math.log2(index + 1) for index, grade in enumerate(grades, 1))
    ideal = dcg(sorted(labels.values(), reverse=True)[:k])
    return {'precision_at_5': p, 'recall_at_5': r, 'f1_at_5': 2*p*r/(p+r) if p+r else 0.,
            'mrr_at_5': 1/first if first else 0., 'hit_rate_at_5': float(bool(n)),
            'map_at_5': ap, 'ndcg_at_5': dcg([labels[item] for item in ranked]) / ideal if ideal else 0.}


def ngrams(words, n):
    return Counter(tuple(words[i:i+n]) for i in range(len(words)-n+1))


def bleu_counts(response, reference):
    candidate, expected = tokens(response), tokens(reference)
    return [(sum((ngrams(candidate, n) & ngrams(expected, n)).values()), sum(ngrams(candidate, n).values())) for n in range(1, 5)], len(candidate), len(expected)


def bleu_from_counts(counts, candidate_len, reference_len):
    # BLEU-4, equal weights, no smoothing; absent/missing n-gram matches => 0.
    if not candidate_len or any(total == 0 or matches == 0 for matches, total in counts):
        return 0.
    bp = min(1., math.exp(1-reference_len/candidate_len))
    return bp * math.exp(sum(math.log(matches/total) for matches, total in counts)/4)


def generation(sample):
    if not isinstance(sample.get('reference'), str) or not sample['reference'].strip():
        raise ValueError('A non-empty reference answer is required.')
    if not isinstance(sample.get('response'), str):
        raise ValueError('A generated response string is required.')
    response, reference = sample['response'], sample['reference']
    a, b = tokens(response), tokens(reference)
    matching = sum((Counter(a) & Counter(b)).values())
    p, r = matching / len(a) if a else 0., matching / len(b) if b else 0.
    previous = [0]*(len(b)+1)
    for word in a:
        current = [0]
        for j, ref_word in enumerate(b, 1):
            current.append(previous[j-1]+1 if word == ref_word else max(previous[j], current[-1]))
        previous = current
    lcs = previous[-1]
    counts, clen, rlen = bleu_counts(response, reference)
    return {'exact_match': float(normalize(response) == normalize(reference)), 'token_precision': p, 'token_recall': r,
            'token_f1': 2*p*r/(p+r) if p+r else 0., 'rouge_l': 2*lcs/(len(a)+len(b)) if a or b else 0.,
            'bleu': bleu_from_counts(counts, clen, rlen)}


def catalog(module):
    rows = []
    if module in ('legal_qa', 'research', 'agentic'):
        for name, label in zip(RETRIEVAL, ('Precision@5', 'Recall@5', 'F1@5', 'MRR@5', 'Hit Rate@5', 'nDCG@5', 'MAP@5')):
            pool = name in ('recall_at_5','f1_at_5','map_at_5','ndcg_at_5')
            rows.append(dict(id=name, label=label, category='Retrieval quality', requirements=['retrieval_annotations' if pool else 'retrieval_rank_labels'], requires='Ranked IDs and complete candidate-pool judgments' if pool else 'Ranked IDs and labels for returned results', supported=True, applicable=True, recommended=True, deterministic=True))
    if module in ('comprehension', 'legal_qa', 'summary', 'agentic'):
        for name, label in zip(GENERATION, ('Exact Match', 'Token Precision', 'Token Recall', 'Token F1', 'BLEU-4', 'ROUGE-L F1')):
            rows.append(dict(id=name, label=label, category='Generation quality', requirements=['response', 'reference'], requires='Generated output and reference answer', supported=True, applicable=True, recommended=name in ('exact_match','token_f1','rouge_l'), deterministic=True))
    if module in ('legal_qa', 'research'):
        for name, label in zip(PERFORMANCE, ('Mean retrieval latency', 'P95 retrieval latency')):
            rows.append(dict(id=name, label=label, category='Performance', requirements=['retrieval_timing'], requires='Recorded retrieval duration', unit='ms', supported=True, applicable=True, recommended=True, deterministic=True))
    if module == 'document_retrieval':
        for name, label in zip(ACQUISITION, ('Download success rate', 'Document coverage', 'Duplicate / cached-file rate', 'Text extraction success', 'Metadata completeness')):
            rows.append(dict(id=name, label=label, category='Document acquisition', requirements=[name], requires='Recorded acquisition counters: '+name, supported=True, applicable=True, recommended=True, deterministic=True))
    if module == 'agentic':
        rows.append(dict(id='execution_completion_rate', label='Execution-step completion', category='Workflow quality', requirements=['execution_steps'], requires='Recorded workflow steps; this is not legal task success', supported=True, applicable=True, recommended=True, deterministic=True))
    return rows


def measured(sample, metric):
    if metric in PERFORMANCE:
        value = sample.get('retrieval_latency_ms')
        if not isinstance(value, (int,float)) or not math.isfinite(value) or value < 0:
            raise ValueError('No measured retrieval duration. Run a search, then sync workspace outputs.')
        return float(value)
    if metric == 'execution_completion_rate':
        steps = sample.get('execution_steps')
        if not isinstance(steps, list) or not steps:
            raise ValueError('No recorded execution steps.')
        return sum(step.get('status') == 'completed' for step in steps)/len(steps)
    counts = sample.get('acquisition') or {}
    keys = {'retrieval_success_rate': ('downloaded','attempted'), 'document_coverage': ('downloaded','expected'), 'duplicate_rate': ('cached','downloaded'), 'parsing_success': ('parsed','parse_attempts'), 'metadata_completeness': ('metadata_present','metadata_expected')}
    num, den = keys[metric]
    a, b = counts.get(num), counts.get(den)
    if not isinstance(a,(int,float)) or not isinstance(b,(int,float)) or not math.isfinite(a) or not math.isfinite(b) or b <= 0 or not 0 <= a <= b:
        raise ValueError(f'Requires recorded {num} and positive {den} counters. Run the acquisition operation, then sync.')
    return a/b
