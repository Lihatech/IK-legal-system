export const EVALUATION_MODULES = {
  'case-comprehension': {
    label: 'Case Comprehension',
    source: 'comprehension',
    workspacePath: '/core',
    description: 'Measure extraction grounding, factual accuracy, semantic similarity, and field completeness.',
  },
  'legal-qa': {
    label: 'Legal QA',
    source: 'legal_qa',
    workspacePath: '/legal-qa',
    description: 'Measure answer grounding, relevance, correctness, retrieval context, and citations.',
  },
  summary: {
    label: 'Summary Extractor',
    source: 'summary',
    workspacePath: '/summary-extractor',
    description: 'Measure summary grounding, coverage, relevance, and invented details.',
  },
  'document-reference': {
    label: 'Document Reference',
    source: 'research',
    workspacePath: '/reference',
    description: 'Measure ranking quality, evidence coverage, and entity retrieval across saved searches.',
  },
  'document-retrieval': {
    label: 'Document Retrieval',
    source: 'document_retrieval',
    catalogKey: 'document_retrieval',
    workspacePath: '/document-retrieval',
    description: 'Measure document acquisition success, coverage, duplicates, parsing, and metadata completeness.',
  },
  agentic: {
    label: 'Agentic AI Assistant',
    source: 'agentic',
    workspacePath: '/agentic-assistant',
    description: 'Evaluate final-answer similarity and recorded workflow-step completion.',
  },
};

export const evaluationPath = (moduleId) => `/evaluation/module/${moduleId}`;
