"""Combine two capture channels for one QA run without deleting raw records."""
from datetime import datetime


def kind(sample):
    if sample.get('record_kind'):
        return sample['record_kind']
    return 'retrieval' if str(sample.get('id','')).startswith('search_') else 'answer' if sample.get('response') else 'unknown'


def timestamp(value):
    try:
        # Naive QA dates were recorded by datetime.now() on this same host.
        return datetime.fromisoformat(str(value).replace('Z','+00:00')).timestamp()
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def ranks_match(answer, event):
    expected, observed = answer.get('retrieved_ids') or [], event.get('retrieved_ids') or []
    return bool(expected) and len(observed) >= len(expected) and observed[:len(expected)] == expected


def annotations_compatible(answer, event):
    for key in ('reference','relevance_labels'):
        if answer.get(key) and event.get(key) and answer[key] != event[key]:
            return False
    return True


def combine(samples):
    answers = [i for i,s in enumerate(samples) if kind(s)=='answer']
    events = [i for i,s in enumerate(samples) if kind(s)=='retrieval']
    links = {}
    for event_index in events:
        event = samples[event_index]
        run_id = event.get('run_id')
        if not run_id:
            continue
        matches = [i for i in answers if str(samples[i].get('run_id') or samples[i].get('id'))==str(run_id) and annotations_compatible(samples[i],event)]
        if len(matches)==1:
            links[event_index] = (matches[0], 'shared_run_id')
    candidates = {}
    for event_index in events:
        if event_index in links or samples[event_index].get('run_id'):
            continue
        event = samples[event_index]
        event_time = timestamp(event.get('captured_at'))
        matches = []
        for answer_index in answers:
            answer = samples[answer_index]
            answer_time = timestamp(answer.get('captured_at'))
            if event_time is None or answer_time is None or not 0 <= answer_time-event_time <= 300:
                continue
            if answer.get('user_input','').strip().casefold() == event.get('user_input','').strip().casefold() and ranks_match(answer,event) and annotations_compatible(answer,event):
                matches.append(answer_index)
        if len(matches)==1:
            candidates[event_index] = matches[0]
    for event_index, answer_index in candidates.items():
        if sum(i==answer_index for i in candidates.values()) == 1 and not any(target==answer_index for target,_ in links.values()):
            links[event_index] = (answer_index, 'legacy_exact_rank_and_time')
    output = {i:{**sample, 'metadata':dict(sample.get('metadata') or {})} for i,sample in enumerate(samples) if i not in links}
    for event_index,(answer_index,method) in links.items():
        answer, event = output[answer_index], samples[event_index]
        meta = answer['metadata']
        meta['linked_retrieval_events'] = [item for item in meta.get('linked_retrieval_events', []) if item.get('id') != event['id']]
        meta['linked_retrieval_events'].append({'id':event['id'], 'method':method,
            'captured_at':event.get('captured_at'), 'retrieval_latency_ms':event.get('retrieval_latency_ms'),
            'retrieval_config':event.get('metadata',{}).get('retrieval_config')})
        if ranks_match(answer,event) or (not answer.get('retrieved_contexts') and not event.get('retrieved_contexts')):
            for key in ('retrieval_latency_ms','retrieval_recorded','retrieval_collection'):
                if key in event:
                    answer[key] = event[key]
            if event.get('metadata',{}).get('retrieval_config'):
                meta['retrieval_config'] = event['metadata']['retrieval_config']
        if not answer.get('reference') and event.get('reference'):
            answer['reference'] = event['reference']
            for key,value in event.get('metadata',{}).items():
                if key.startswith('reference'):
                    meta[key] = value
    return list(output.values())
