import React from 'react';

export default function PresetWorkflows({ onSelectWorkflow, darkMode = false, loading = false }) {
  const presets = [
    {
      id: 'case_intake',
      title: 'End-to-End Case Intake & Synopsis',
      badge: 'Ports 8000 + 8003',
      desc: 'Extract legal parties, statutory sections invoked, factual background, and generate an executive ratio decidendi summary.',
      prompt: 'Perform complete Case Intake & Analysis on available judgments. Extract parties, statutory sections invoked, and generate an executive summary with key precedents.'
    },
    {
      id: 'judgment_qa',
      title: 'Kanoon Retrieval & Precedent QA',
      badge: 'Ports 8004 + 8002',
      desc: 'Retrieve Supreme Court judgments on Section 302 IPC, ingest into the Semantic Knowledge Base, and evaluate circumstantial evidence standards.',
      prompt: 'Retrieve Supreme Court judgments on Section 302 IPC, stream into the knowledge base, and evaluate whether circumstantial evidence alone is sufficient for conviction.'
    },
    {
      id: 'precedent_search',
      title: 'Federated Precedent Search',
      badge: 'Ports 8001 + 8002 + 8004',
      desc: 'Multi-module vector and citation research across FAISS vector DB, case index, and local repository.',
      prompt: 'Conduct federated precedent research across all knowledge bases for anticipatory bail under Section 438 CrPC in economic offences.'
    },
    {
      id: 'statutory_compliance',
      title: 'Statutory Compliance & Review',
      badge: 'All 4 Agents + Human Gate',
      desc: 'Verify statutory compliance, ratio decidendi, and flag points requiring judicial approval.',
      prompt: 'Analyze statutory principles and judicial discretion for quashing FIR under Section 482 CrPC and flag points requiring judicial approval.'
    }
  ];

  return (
    <div className="mb-6">
      <div className="flex items-center justify-between mb-3">
        <h4 className={`text-xs font-bold uppercase tracking-wider ${darkMode ? 'text-gray-400' : 'text-gray-600'}`}>
          🚀 Multi-Agent Autonomous Workflows
        </h4>
        <span className="text-[11px] text-indigo-500">One-click multi-module execution</span>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
        {presets.map((p) => (
          <button
            key={p.id}
            onClick={() => onSelectWorkflow(p.prompt)}
            disabled={loading}
            className={`p-3.5 rounded-xl border text-left transition-all hover:scale-[1.02] ${
              darkMode
                ? 'bg-slate-800/80 border-slate-700 hover:border-indigo-500 text-white'
                : 'bg-white border-gray-200 hover:border-indigo-500 text-gray-900 shadow-sm'
            } disabled:opacity-50`}
          >
            <div className="flex justify-between items-center mb-1.5">
              <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300">
                {p.badge}
              </span>
              <span className="text-xs text-indigo-500">▶</span>
            </div>
            <h5 className="font-semibold text-xs mb-1 line-clamp-1">{p.title}</h5>
            <p className={`text-[11px] line-clamp-2 ${darkMode ? 'text-gray-400' : 'text-gray-600'} leading-snug`}>
              {p.desc}
            </p>
          </button>
        ))}
      </div>
    </div>
  );
}

