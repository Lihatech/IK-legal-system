"""Deterministic reference comparison for extracted fields.

Lists/dicts compare normalized atomic values. Prose fields compare token
multisets; these lexical scores do not measure factual correctness.
"""
import re
import json
from datetime import datetime
import unicodedata
from collections import Counter

METRICS = ('extraction_precision', 'extraction_recall', 'extraction_f1', 'exact_match')


def normalize(value):
    return ' '.join(unicodedata.normalize('NFKC', str(value)).casefold().split())


def units(value):
    if isinstance(value, dict):
        return Counter((normalize(key), normalize(item)) for key, item in value.items())
    if isinstance(value, list):
        return Counter(normalize(item) for item in value)
    return Counter(re.findall(r'\w+', normalize(value)))


def field_policy(field):
    if field in ('Date', 'Bench / Court', 'Case Title & Citation'):
        return 'normalized_field_match'
    return 'atomic_values' if field in ('Parties', 'Statutes', 'Sections', 'Citations') else 'lexical_overlap'


def prepare(value, field):
    if isinstance(value, str) and value.strip().startswith(('[', '{')):
        try:
            return json.loads(value)
        except ValueError:
            pass
    if field == 'Date':
        cleaned = re.sub(r'(\d)(st|nd|rd|th)\b', r'\1', normalize(value)).replace(',', '')
        for pattern in ('%d %B %Y', '%d %b %Y', '%Y-%m-%d', '%d/%m/%Y', '%d.%m.%Y', '%d-%m-%Y'):
            try:
                return datetime.strptime(cleaned, pattern).date().isoformat()
            except ValueError:
                continue
    return value


def compare(response, reference, field=''):
    if reference is None or reference == '' or reference == [] or reference == {}:
        raise ValueError('A non-empty reference extraction is required.')
    response, reference = prepare(response, field), prepare(reference, field)
    if field_policy(field) == 'normalized_field_match':
        predicted, expected = Counter([normalize(response)]) if response else Counter(), Counter([normalize(reference)])
    else:
        predicted, expected = units(response), units(reference)
    overlap = sum((predicted & expected).values())
    precision = overlap / sum(predicted.values()) if predicted else 0.0
    recall = overlap / sum(expected.values()) if expected else 0.0
    exact = float(normalize(response) == normalize(reference))
    return {
        'extraction_precision': precision,
        'extraction_recall': recall,
        'extraction_f1': 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
        'exact_match': exact,
    }
