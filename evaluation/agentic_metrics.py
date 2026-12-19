"""Recorded operational outcomes. These metrics do not establish legal task success."""
import math
from statistics import mean


def augment(report, samples):
    for metric in report['metrics']:
        if metric['id'] == 'recall_at_5':
            metric.update(label='Estimated Recall@5', description='Recall within the saved local collection or finite IK/web candidate pool. Partial pools cover readable evidence only; scopes are shown per question.')
        elif metric['id'] == 'f1_at_5':
            metric.update(label='Estimated F1@5', description='Per-question harmonic mean of Precision and Recall within that question’s recorded scope.')
    lookup = {str(sample['id']):sample for sample in samples}
    definitions = [
        ('execution_completion_rate', 'Execution-step Completion', 'Completed recorded steps; completion does not imply useful evidence or a legally correct answer.', 'completed steps / recorded steps', 'ratio'),
        ('source_access_success', 'Source Access Success', 'Final readable access outcomes, excluding attempt-start notifications.', 'successful source accesses / final access outcomes', 'ratio'),
        ('answer_check_pass_rate', 'Requested-content Check Pass Rate', 'Recorded structural checks for requested content; not factual correctness.', 'passed checks / recorded checks', 'ratio'),
        ('workflow_block_rate', 'Workflow Block Rate', 'Recorded runs ending blocked or failed.', 'blocked or failed runs / known-status runs', 'ratio'),
        ('workflow_latency', 'Workflow Duration', 'Total measured workflow duration, separate from retrieval duration.', 'sum(workflow milliseconds) / timed workflows', 'ms'),
    ]
    for row in report['questions']:
        sample = lookup[row['id']]
        row['retrieval_unit'] = sample.get('retrieval_unit', 'candidate_document')
        row['source_origin'] = sample.get('source_origin', '')
        reasons = row.setdefault('metric_reasons', {})
        steps = [step for step in sample.get('execution_steps', []) if isinstance(step, dict)]
        if steps:
            row['metrics']['execution_completion_rate'] = sum(step.get('status') == 'completed' for step in steps)/len(steps)
        else:
            reasons['execution_completion_rate'] = 'Execution steps were not recorded.'
        outcomes = {}
        for stage_index, step in enumerate(steps):
            for access in step.get('output_data', {}).get('accessed_sources', []):
                if access.get('status') in ('accessed', 'failed'):
                    outcomes[(stage_index, access.get('url') or access.get('title'))] = access['status']
        if outcomes:
            row['metrics']['source_access_success'] = sum(value == 'accessed' for value in outcomes.values())/len(outcomes)
        else:
            reasons['source_access_success'] = 'No source access outcomes were recorded (local KB hits need no website access).'
        checks = sample.get('answer_checks') or []
        checks = [check for check in checks if isinstance(check, dict) and isinstance(check.get('passed'), bool)]
        if checks:
            row['metrics']['answer_check_pass_rate'] = sum(check['passed'] for check in checks)/len(checks)
        else:
            reasons['answer_check_pass_rate'] = 'No requested-content checks were recorded.'
        status = sample.get('workflow_status')
        if status in ('blocked','failed','approved','rejected','awaiting_review','completed','verified'):
            row['metrics']['workflow_block_rate'] = float(status in ('blocked','failed'))
        duration = sample.get('workflow_latency_ms')
        if isinstance(duration, (int,float)) and math.isfinite(duration) and duration > 0:
            row['metrics']['workflow_latency'] = duration
        else:
            reasons['workflow_latency'] = 'A positive measured total workflow duration was not saved.'
    for key, label, description, formula, unit in definitions:
        values = [row['metrics'][key] for row in report['questions'] if key in row['metrics']]
        report['metrics'].append({'id':key, 'label':label, 'description':description, 'formula':formula, 'unit':unit,
            'category':'workflow', 'direction':'lower' if key == 'workflow_block_rate' else 'higher',
            'value':mean(values) if values else None, 'valid_samples':len(values),
            'actual_calculation':f'{sum(values):.4f} / {len(values)} recorded workflows = {mean(values):.4f}' if values else 'Required measurements were not recorded.'})
    report['retrieval_unit'] = 'candidate_document'
    report['method'] = 'Per-route candidate-document relevance uses actual text and maximum cosine similarity over 120-word windows. Workflow metrics use recorded execution outcomes.'
    return report
