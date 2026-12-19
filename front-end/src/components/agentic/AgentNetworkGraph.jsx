import React from 'react';

export default function AgentNetworkGraph({ activeAgents = [], steps = [], currentStep = null, darkMode = false, requiresApproval = false }) {
  const agents = [
    { id: 'document_assistant', name: 'Document Assistant', short: 'Document QA', color: 'from-blue-500 to-indigo-600', border: 'border-blue-400', badge: 'Source evidence', desc: 'Focused questions using retrieved text or an optional PDF' },
    { id: 'reference_agent', name: 'Reference Verification Agent', short: 'References', color: 'from-indigo-500 to-blue-600', border: 'border-indigo-400', badge: 'Source pages', desc: 'Cited cases, rules, statutes and principles' },
    {
      id: 'judgment_summarization_agent',
      name: 'Judgment Summarization Agent',
      short: 'Summarizer',
      color: 'from-amber-500 to-orange-600',
      border: 'border-amber-400',
      badge: 'Agentic workflow',
      desc: 'Executive summaries & ratio decidendi'
    },
    {
      id: 'legal_qa_agent',
      name: 'Legal Question Answering Agent',
      short: 'Legal QA',
      color: 'from-purple-500 to-indigo-600',
      border: 'border-purple-400',
      badge: 'Agentic workflow',
      desc: 'RAG question answering & citations'
    },
    {
      id: 'document_retrieval_agent',
      name: 'Document Retrieval Agent',
      short: 'Doc Retrieval',
      color: 'from-cyan-500 to-blue-600',
      border: 'border-cyan-400',
      badge: 'Evidence discovery',
      desc: 'Vector databases → Indian Kanoon → official web sources'
    },
    {
      id: 'case_processing_agent',
      name: 'Case Processing Agent',
      short: 'Case Processor',
      color: 'from-emerald-500 to-teal-600',
      border: 'border-emerald-400',
      badge: 'Agentic workflow',
      desc: 'Case intake, entities & research'
    }
  ];

  return (
    <div className={`p-6 rounded-2xl border transition-all ${
      darkMode ? 'bg-slate-800/80 border-slate-700 shadow-2xl' : 'bg-white border-gray-200 shadow-xl'
    }`}>
      {/* Top Banner */}
      <div className="flex flex-wrap items-center justify-between gap-4 mb-6 pb-4 border-b border-gray-200 dark:border-slate-700">
        <div>
          <span className="text-xs uppercase tracking-wider font-semibold text-indigo-500 dark:text-indigo-400">
            Figure 1: Architecture
          </span>
          <h3 className={`text-lg font-serif font-bold ${darkMode ? 'text-white' : 'text-gray-800'}`}>
            Agentic AI Driven Judicial Assistance System
          </h3>
        </div>
        <div className="flex items-center gap-3">
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300 border border-emerald-300 dark:border-emerald-700">
            <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse"></span>
            {activeAgents.length} Selected Specialists
          </span>
          {requiresApproval && (
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300 border border-amber-300 dark:border-amber-700 animate-bounce">
              ⚠️ Human Approval Required
            </span>
          )}
        </div>
      </div>

      {/* Main Agent Container Box */}
      <div className={`p-5 rounded-xl border-2 border-dashed ${
        darkMode ? 'bg-slate-900/60 border-indigo-500/40' : 'bg-indigo-50/40 border-indigo-300'
      } relative mb-6`}>
        <div className="absolute -top-3 left-4 px-2 py-0.5 rounded text-xs font-bold tracking-wide bg-indigo-600 text-white uppercase">
          Agentic AI System (Multi-Agent Swarm)
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 mt-2">
          {agents.map((agent) => {
            const isPlanned = activeAgents.includes(agent.id);
            const isCurrentlyActive = currentStep && currentStep.agent_name === agent.id;
            const executed = [...steps].reverse().find(step => step.agent_name === agent.id);

            return (
              <div
                key={agent.id}
                className={`p-4 rounded-xl border transition-all duration-300 relative ${
                  isCurrentlyActive
                    ? 'ring-2 ring-indigo-500 shadow-lg scale-105 ' + (darkMode ? 'bg-slate-800 border-indigo-400' : 'bg-white border-indigo-500')
                    : isPlanned
                    ? darkMode ? 'bg-slate-800/90 border-slate-600' : 'bg-white border-gray-300'
                    : darkMode ? 'bg-slate-900/40 border-slate-800 opacity-60' : 'bg-gray-50 border-gray-200 opacity-70'
                }`}
              >
                {/* Active Indicator Pulse */}
                {isCurrentlyActive && (
                  <span className="absolute -top-1.5 -right-1.5 flex h-4 w-4">
                    <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-indigo-400 opacity-75"></span>
                    <span className="relative inline-flex rounded-full h-4 w-4 bg-indigo-600 text-[9px] text-white font-bold items-center justify-center">▶</span>
                  </span>
                )}

                <div className="flex items-center justify-between mb-2">
                  <span className={`text-[10px] font-bold px-2 py-0.5 rounded bg-gradient-to-r ${agent.color} text-white`}>
                    {agent.short}
                  </span>
                  <span className={`text-[10px] font-mono px-1.5 py-0.5 rounded ${
                    darkMode ? 'bg-slate-700 text-gray-300' : 'bg-gray-200 text-gray-700'
                  }`}>
                    {agent.badge}
                  </span>
                </div>

                <h4 className={`text-sm font-semibold mb-1 line-clamp-1 ${darkMode ? 'text-white' : 'text-gray-900'}`}>
                  {agent.name}
                </h4>
                <p className={`text-xs ${darkMode ? 'text-gray-400' : 'text-gray-600'} leading-relaxed`}>
                  {agent.desc}
                </p>

                {isPlanned && (
                  <div className="mt-3 pt-2 border-t border-gray-200 dark:border-slate-700 flex items-center justify-between text-[11px]">
                    <span className="text-emerald-500 font-medium">● {executed?.status || 'Planned'}</span>
                    {isCurrentlyActive && <span className="text-indigo-500 font-bold animate-pulse">Running...</span>}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* Bottom Knowledge Layer & Human Review Nodes */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
        {/* LLMs Node */}
        <div className={`p-3 rounded-xl border flex items-center gap-3 ${
          darkMode ? 'bg-slate-900/50 border-slate-700 text-gray-300' : 'bg-gray-50 border-gray-200 text-gray-700'
        }`}>
          <div className="p-2 rounded-lg bg-blue-100 text-blue-700 dark:bg-blue-900/50 dark:text-blue-300">
            🧠
          </div>
          <div>
            <div className="font-semibold text-gray-900 dark:text-white">Large Language Models</div>
            <div className="text-[11px] text-gray-500 dark:text-gray-400">OpenAI GPT-4o / GPT-4o-mini</div>
          </div>
        </div>

        {/* Semantic Knowledge Base Node */}
        <div className={`p-3 rounded-xl border flex items-center gap-3 ${
          darkMode ? 'bg-slate-900/50 border-slate-700 text-gray-300' : 'bg-gray-50 border-gray-200 text-gray-700'
        }`}>
          <div className="p-2 rounded-lg bg-purple-100 text-purple-700 dark:bg-purple-900/50 dark:text-purple-300">
            📚
          </div>
          <div>
            <div className="font-semibold text-gray-900 dark:text-white">Semantic Knowledge Base</div>
            <div className="text-[11px] text-gray-500 dark:text-gray-400">FAISS Vectors + Case Indices + Kanoon PDFs</div>
          </div>
        </div>

        {/* Human Review and Approval Node */}
        <div className={`p-3 rounded-xl border flex items-center gap-3 ${
          requiresApproval
            ? 'bg-amber-50 border-amber-300 dark:bg-amber-950/40 dark:border-amber-700 text-amber-900 dark:text-amber-200'
            : darkMode ? 'bg-slate-900/50 border-slate-700 text-gray-300' : 'bg-gray-50 border-gray-200 text-gray-700'
        }`}>
          <div className={`p-2 rounded-lg ${
            requiresApproval ? 'bg-amber-200 text-amber-800 dark:bg-amber-900' : 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/50 dark:text-emerald-300'
          }`}>
            ⚖️
          </div>
          <div>
            <div className="font-semibold text-gray-900 dark:text-white">Human Review & Approval</div>
            <div className="text-[11px] text-gray-500 dark:text-gray-400">
              {requiresApproval ? 'Answer awaiting a decision' : 'Human review available after generation'}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

