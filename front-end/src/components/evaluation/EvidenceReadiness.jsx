import { useEffect, useState } from 'react';
import { EVAL_API } from '../../config/api';

export default function EvidenceReadiness({ module, refreshKey, onUsePrepared }) {
  const [coverage, setCoverage] = useState(null);
  useEffect(() => {
    const controller = new AbortController();
    setCoverage(null);
    fetch(`${EVAL_API}/evidence/coverage/${module}`, { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(10000)]) }).then((response) => response.ok ? response.json() : null).then(setCoverage).catch(() => {});
    return () => controller.abort();
  }, [module, refreshKey]);
  if (!coverage) return null;
  return <section className="module-eval-panel module-eval-target-panel"><h2>Real evidence and annotation readiness</h2><p>{coverage.documents} indexed PDF judgments · {coverage.samples} samples · {coverage.source_linked} samples with exact saved-text matches to available PDFs.</p><p>{module === 'research' ? 'Retrieval metrics do not require reference answers. Grade the actual returned documents in the review panel below.' : `${coverage.missing_references} samples still need a reference.`} {coverage.samples_with_relevance_labels} samples have relevance annotations. A matching PDF is source evidence, not an automatically verified answer or relevance grade.</p>{onUsePrepared && coverage.samples > coverage.missing_references && <button type="button" className="app-button" onClick={onUsePrepared}>Use {coverage.samples-coverage.missing_references} samples with existing references</button>}<p>Choose a saved sample and open its review panel to browse the actual PDF pages, select an exact reference excerpt, record your review, or grade actual retrieved/index chunks. Historical cases absent from the available PDFs remain unlinked.</p><details><summary>Sample evidence status</summary>{coverage.items.map((item) => <p key={item.id}>{item.id}: {item.source_matches.length ? item.source_matches.map((match) => match.filename).join('; ') : 'No exact PDF text match'} · reference: {item.reference_present ? item.reference_type : 'missing'} · relevance labels: {item.relevance_labels_present ? 'present' : 'missing'}</p>)}</details></section>;
}
