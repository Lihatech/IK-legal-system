import React, { useState } from 'react';

function stepOutcome(step) {
  const selected = step.output_data?.source;
  const access = step.output_data?.accessed_sources || [];
  const checks = step.output_data?.answer_checks || [];
  const failedChecks = checks.filter((check) => !check.passed);
  if (step.output_data?.skipped) return { label: 'Skipped by source rule', tone: 'amber', detail: step.output_data.reason || step.output_summary };
  if (failedChecks.length) return { label: 'Check failed', tone: 'red', detail: failedChecks.map((check) => check.label).join(', ') };
  if (selected) return { label: 'Source selected', tone: 'green', detail: selected.filename };
  if (access.some((item) => item.status === 'failed') && !access.some((item) => item.status === 'accessed')) return { label: 'Access failed', tone: 'red', detail: 'The website did not return readable source text.' };
  if (/search|retriev/i.test(step.action_description || '')) return { label: 'No match', tone: 'amber', detail: 'No sufficiently relevant source was selected at this stage.' };
  if (step.status === 'failed') return { label: 'Failed', tone: 'red', detail: step.output_summary };
  return { label: 'Completed', tone: 'green', detail: step.output_summary };
}

const outcomeStyles = {
  green: 'border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-300',
  amber: 'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-300',
  red: 'border-red-200 bg-red-50 text-red-800 dark:border-red-800 dark:bg-red-950/30 dark:text-red-300',
};

export default function AgentThoughtTrace({ steps = [], messages = [], darkMode = false }) {
  const [expandedSteps, setExpandedSteps] = useState(() => new Set());
  const [activeTab, setActiveTab] = useState('steps'); // 'steps' | 'messages'
  const toggleStep = (index) => setExpandedSteps((current) => {
    const next = new Set(current);
    if (next.has(index)) next.delete(index); else next.add(index);
    return next;
  });

  return (
    <div className={`p-6 rounded-2xl border transition-all ${
      darkMode ? 'bg-slate-800/80 border-slate-700' : 'bg-white border-gray-200 shadow-lg'
    }`}>
      {/* Tab Switcher */}
      <div className="flex items-center justify-between mb-4 border-b border-gray-200 dark:border-slate-700 pb-3">
        <div className="flex gap-2">
          <button
            onClick={() => setActiveTab('steps')}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all ${
              activeTab === 'steps'
                ? 'bg-indigo-600 text-white shadow'
                : darkMode ? 'text-gray-400 hover:text-white' : 'text-gray-600 hover:text-gray-900'
            }`}
          >
            ⚡ Autonomous Steps ({steps.length})
          </button>
          <button
            onClick={() => setActiveTab('messages')}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all ${
              activeTab === 'messages'
                ? 'bg-indigo-600 text-white shadow'
                : darkMode ? 'text-gray-400 hover:text-white' : 'text-gray-600 hover:text-gray-900'
            }`}
          >
            💬 Agent Communication Bus ({messages.length})
          </button>
        </div>
        <span className="text-xs font-mono text-gray-500">Live Agentic Trace</span>
      </div>

      {/* Steps View */}
      {activeTab === 'steps' && (
        <div className="space-y-3">
          {steps.length > 0 && <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-indigo-50 px-4 py-3 text-xs text-indigo-900 dark:bg-indigo-950/30 dark:text-indigo-200">
            <span><strong>How to read this:</strong> “Completed” means the step ran. The outcome badge tells you whether it found and selected evidence.</span>
            <div className="flex gap-2"><button type="button" onClick={() => setExpandedSteps(new Set(steps.map((_, index) => index)))} className="min-h-9 rounded-lg border border-indigo-200 bg-white px-3 font-bold text-indigo-700 dark:border-indigo-800 dark:bg-slate-900 dark:text-indigo-300">Expand all</button><button type="button" onClick={() => setExpandedSteps(new Set())} className="min-h-9 rounded-lg px-3 font-bold text-indigo-700 hover:bg-indigo-100 dark:text-indigo-300 dark:hover:bg-slate-800">Collapse all</button></div>
          </div>}
          {steps.length === 0 ? (
            <p className="text-xs text-gray-500 italic py-4 text-center">No agent steps recorded yet.</p>
          ) : (
            steps.map((step, idx) => {
              const isExpanded = expandedSteps.has(idx);
              const outcome = stepOutcome(step);
              return (
                <div
                  key={step.step_id || idx}
                  className={`border rounded-xl transition-all ${
                    darkMode ? 'bg-slate-900/60 border-slate-700' : 'bg-gray-50 border-gray-200'
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => toggleStep(idx)}
                    aria-expanded={isExpanded}
                    className="w-full p-3.5 flex items-center justify-between cursor-pointer select-none text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-indigo-500"
                  >
                    <div className="flex items-center gap-3">
                      <span className="w-6 h-6 rounded-full bg-indigo-100 text-indigo-700 dark:bg-indigo-900/50 dark:text-indigo-300 font-bold text-xs flex items-center justify-center">
                        {idx + 1}
                      </span>
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-bold text-indigo-500 dark:text-indigo-400 uppercase">
                            {step.agent_name.replace(/_/g, ' ')}
                          </span>
                          <span className={`text-[10px] px-2 py-0.5 rounded-full font-medium ${
                            step.status === 'completed'
                              ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300'
                              : step.status === 'requires_review'
                              ? 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300'
                              : 'bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300'
                          }`}>
                            {step.status}
                          </span>
                          <span className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${outcomeStyles[outcome.tone]}`}>{outcome.label}</span>
                        </div>
                        <p className={`text-xs mt-0.5 line-clamp-1 ${darkMode ? 'text-gray-300' : 'text-gray-700'}`}>
                          {step.action_description}
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center gap-3 text-xs text-gray-500">
                      {step.latency_seconds > 0 && <span>⏱️ {step.latency_seconds}s</span>}
                      <span>{isExpanded ? '▲' : '▼'}</span>
                    </div>
                  </button>
                  <div className={`border-t px-4 py-2 text-xs ${outcomeStyles[outcome.tone]}`}><strong>Outcome:</strong> {outcome.detail}</div>

                  {/* Expanded Tool Details */}
                  {isExpanded && (
                    <div className={`p-4 border-t text-xs space-y-3 ${
                      darkMode ? 'border-slate-800 bg-slate-950/40 text-gray-300' : 'border-gray-200 bg-white text-gray-700'
                    }`}>
                      <div>
                        <span className="font-semibold text-gray-900 dark:text-white">Output Summary: </span>
                        <span>{step.output_summary}</span>
                      </div>

                      {step.output_data?.accessed_sources?.length > 0 && (
                        <div>
                          <span className="mb-2 block font-semibold text-gray-900 dark:text-white">Source access audit</span>
                          <div className="space-y-2">
                            {step.output_data.accessed_sources.map((source, sourceIndex) => (
                              <div key={`${source.url}-${source.status}-${sourceIndex}`} className={`rounded-lg border p-3 ${source.status === 'accessed' ? 'border-emerald-200 bg-emerald-50 dark:border-emerald-800 dark:bg-emerald-950/30' : source.status === 'failed' ? 'border-red-200 bg-red-50 dark:border-red-800 dark:bg-red-950/30' : 'border-slate-200 bg-slate-50 dark:border-slate-700 dark:bg-slate-900'}`}>
                                <div className="flex flex-wrap items-center justify-between gap-2"><strong>{source.service}</strong><span className="rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase">{source.status}</span></div>
                                <p className="mt-1 break-words">{source.title}</p>
                                {source.url && <a href={source.url} target="_blank" rel="noreferrer" className="mt-1 block break-all font-mono text-[11px] text-indigo-600 underline dark:text-indigo-300">{source.url}</a>}
                                {source.detail && <p className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">{source.detail}</p>}
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {step.tool_calls && step.tool_calls.length > 0 && (
                        <div>
                          <span className="font-semibold text-gray-900 dark:text-white block mb-1">
                            Dispatched Microservice Tools ({step.tool_calls.length}):
                          </span>
                          <div className="space-y-1.5 pl-2 border-l-2 border-indigo-400">
                            {step.tool_calls.map((call, cIdx) => (
                              <div key={cIdx} className="font-mono text-[11px] p-2 rounded bg-gray-100 dark:bg-slate-900 flex justify-between items-center">
                                <div>
                                  <span className="font-bold text-indigo-600 dark:text-indigo-400">{call.tool_name}</span>
                                  <span className="text-gray-500 ml-2">→ {call.target_module}</span>
                                </div>
                                <div className="text-gray-400">
                                  {call.latency_ms}ms | {call.status}
                                </div>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {step.requires_human_approval && (
                        <div className="p-2.5 rounded-lg bg-amber-50 dark:bg-amber-950/40 border border-amber-300 dark:border-amber-700 text-amber-900 dark:text-amber-200">
                          ⚠️ This step produced legal determinations flagged for Judicial Review & Approval.
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>
      )}

      {/* Messages View */}
      {activeTab === 'messages' && (
        <div className="space-y-2.5">
          {messages.length === 0 ? (
            <p className="text-xs text-gray-500 italic py-4 text-center">No inter-agent messages exchanged.</p>
          ) : (
            messages.map((msg, mIdx) => (
              <div
                key={mIdx}
                className={`p-3 rounded-xl border text-xs flex items-center justify-between ${
                  darkMode ? 'bg-slate-900/60 border-slate-700 text-gray-300' : 'bg-gray-50 border-gray-200 text-gray-800'
                }`}
              >
                <div className="flex items-center gap-2">
                  <span className="font-mono font-bold text-indigo-600 dark:text-indigo-400">
                    {msg.sender.replace(/_/g, ' ')}
                  </span>
                  <span className="text-gray-400">➜</span>
                  <span className="font-mono font-semibold text-purple-600 dark:text-purple-400">
                    {msg.recipient.replace(/_/g, ' ')}
                  </span>
                  <span className="text-gray-500 ml-2">({msg.message_type})</span>
                </div>
                <div className="text-[11px] text-gray-400">
                  {msg.summary}
                </div>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}

