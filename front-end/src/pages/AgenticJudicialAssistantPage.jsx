import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import Header from '../components/dashboard/Header';
import ModuleBackButton from '../components/dashboard/ModuleBackButton';
import ModuleWorkspaceTabs from '../components/evaluation/ModuleWorkspaceTabs';
import Footer from '../components/dashboard/Footer';
import AgentNetworkGraph from '../components/agentic/AgentNetworkGraph';
import AgentThoughtTrace from '../components/agentic/AgentThoughtTrace';
import HumanApprovalModal from '../components/agentic/HumanApprovalModal';
import PresetWorkflows from '../components/agentic/PresetWorkflows';
import WorkflowProgress from '../components/agentic/WorkflowProgress';
import { AGENTIC_API } from '../config/api';

const historyStatuses = [
  ['all', 'All'],
  ['awaiting_review', 'Pending'],
  ['approved', 'Approved'],
  ['rejected', 'Rejected'],
];

function parseReport(text) {
  const lines = String(text || '').split(/\r?\n/);
  let title = 'Generated legal report';
  let current = { heading: '', lines: [] };
  const sections = [];
  for (const line of lines) {
    const heading = line.match(/^#{1,3}\s+(.+)$/);
    if (heading) {
      if (current.heading || current.lines.some((item) => item.trim())) sections.push(current);
      if (title === 'Generated legal report') title = heading[1].trim();
      current = { heading: heading[1].trim(), lines: [] };
    } else {
      current.lines.push(line);
    }
  }
  if (current.heading || current.lines.some((item) => item.trim())) sections.push(current);
  if (sections[0]?.heading === title) sections[0].heading = 'Overview';
  return { title, sections };
}

function ReportLines({ lines, darkMode }) {
  return <div className="space-y-2">{lines.filter((line) => line.trim()).map((line, index) => line.trim().startsWith('- ')
    ? <div className="flex items-start gap-2" key={index}><span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-500"/><span>{line.trim().slice(2)}</span></div>
    : <p className={`whitespace-pre-wrap leading-7 ${darkMode ? 'text-slate-300' : 'text-slate-700'}`} key={index}>{line}</p>)}</div>;
}

function StructuredAgentReport({ text, darkMode }) {
  const report = parseReport(text);
  return <div>
    <h2 className="text-xl font-bold tracking-tight sm:text-2xl">{report.title}</h2>
    <div className="mt-5 grid gap-4 lg:grid-cols-2">
      {report.sections.map((section, index) => <section className={`rounded-xl border p-5 ${darkMode ? 'border-slate-700 bg-slate-900/35' : 'border-slate-200 bg-slate-50/70'} ${index === 0 ? 'lg:col-span-2' : ''}`} key={`${section.heading}-${index}`}>
        <h3 className="mb-3 text-sm font-bold text-indigo-700 dark:text-indigo-300">{section.heading || 'Answer'}</h3>
        <ReportLines lines={section.lines} darkMode={darkMode}/>
      </section>)}
    </div>
  </div>;
}

export default function AgenticJudicialAssistantPage() {
  const [darkMode, setDarkMode] = useState(false);
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(false);
  const [systemStatus, setSystemStatus] = useState(null);
  const [activeTab, setActiveTab] = useState('report'); // 'report' | 'trace' | 'tools'
  const [lastResponse, setLastResponse] = useState(null);
  const [pendingApprovals, setPendingApprovals] = useState([]);
  const [error, setError] = useState('');
  const [sourcePath, setSourcePath] = useState('');
  const [uploading, setUploading] = useState(false);
  const [uploadedName, setUploadedName] = useState('');
  const [duplicateUpload, setDuplicateUpload] = useState(null);
  const [progress, setProgress] = useState('');
  const [runProgress, setRunProgress] = useState(null);
  const [showArchitecture, setShowArchitecture] = useState(false);
  const [showSourceOptions, setShowSourceOptions] = useState(false);
  const [reuseNotice, setReuseNotice] = useState('');
  const [reviewDeferred, setReviewDeferred] = useState(false);
  const [taskHistory, setTaskHistory] = useState([]);
  const [historyStatus, setHistoryStatus] = useState('all');
  const [historyQuery, setHistoryQuery] = useState('');
  const [selectedTaskId, setSelectedTaskId] = useState(null);
  const navigate = useNavigate();
  const historyCounts = taskHistory.reduce((counts, task) => {
    const status = task.workflow_status || 'awaiting_review';
    counts.all += 1;
    counts[status] = (counts[status] || 0) + 1;
    return counts;
  }, { all: 0, awaiting_review: 0, approved: 0, rejected: 0 });
  const visibleHistory = taskHistory.filter((task) => {
    const status = task.workflow_status || 'awaiting_review';
    const matchesStatus = historyStatus === 'all' || status === historyStatus;
    const searchable = `${task.request || ''} ${task.final_response || ''} ${task.report_kind || ''}`.toLowerCase();
    return matchesStatus && searchable.includes(historyQuery.trim().toLowerCase());
  });
  const sourceAccessLog = (lastResponse?.execution_steps || []).flatMap((step) => step.output_data?.accessed_sources || []);
  const selectedSource = [...(lastResponse?.execution_steps || [])].reverse().find((step) => step.output_data?.source)?.output_data?.source;
  const answerChecks = lastResponse?.diagnostics?.answer_checks || [];

  // Dark mode setup
  const toggleDarkMode = () => {
    const next = !darkMode;
    setDarkMode(next);
    localStorage.setItem('darkMode', next ? 'true' : 'false');
  };

  useEffect(() => {
    const saved = localStorage.getItem('darkMode');
    if (saved !== null) {
      setDarkMode(saved === 'true');
    } else {
      const pref = window.matchMedia('(prefers-color-scheme: dark)').matches;
      setDarkMode(pref);
    }
    fetchSystemStatus();
    fetchTaskHistory();
  }, []);

  const fetchSystemStatus = async () => {
    try {
      const res = await fetch(`${AGENTIC_API}/agent/status`);
      if (res.ok) {
        const data = await res.json();
        setSystemStatus(data);
      }
    } catch (err) {
      console.log('Agent status fetch note:', err);
    }
  };

  const fetchTaskHistory = async () => {
    try {
      const res = await fetch(`${AGENTIC_API}/agent/tasks`);
      if (res.ok) {
        const data = await res.json();
        setTaskHistory([...(data.tasks || [])].reverse());
      }
    } catch (err) {
      console.log('Agent history fetch note:', err);
    }
  };

  const handleSendQuery = async (userText, options = {}) => {
    if (loading || uploading) return;
    const textToSend = userText || query;
    if (!textToSend.trim()) return;
    const forceRerun = Boolean(options.forceRerun);

    setLoading(true);
    setProgress('Connecting to agentic service…');
    setRunProgress({ stage: 'Connecting to agentic service', next: sourcePath.trim() ? 'Read selected PDF' : 'Search vector databases', events: [] });
    setLastResponse(null);
    setPendingApprovals([]);
    setError('');
    setReuseNotice('');
    setReviewDeferred(false);
    if (forceRerun) setReuseNotice('Starting a fresh run with the original question. Saved history will remain unchanged.');
    try {
      const res = await fetch(`${AGENTIC_API}/agent/jobs`, {
        signal: AbortSignal.timeout(15000),
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: textToSend,
          context_data: sourcePath.trim() ? { file_path: sourcePath.trim() } : {},
          force_rerun: forceRerun,
        })
      });

      if (!res.ok) {
        throw new Error(`Agent service responded with status ${res.status}`);
      }

      const job = await res.json();
      if (job.reused_existing) {
        setReuseNotice(job.reuse_type === 'running'
          ? 'This workflow is already running. Showing the existing run.'
          : 'Matching completed workflow found. Opening the existing result without running the agents again.');
      }
      const started = Date.now();
      let data;
      let firstPoll = true;
      while (true) {
        if (!firstPoll || !job.reused_existing) await new Promise(resolve => setTimeout(resolve, 2000));
        firstPoll = false;
        const statusResponse = await fetch(`${AGENTIC_API}/agent/jobs/${job.job_id}`, { signal: AbortSignal.timeout(15000) });
        const status = await statusResponse.json();
        if (!statusResponse.ok) throw new Error(status.detail || 'Could not check run status');
        setProgress(`${status.progress?.stage || 'Queued'} · ${Math.round((Date.now() - started) / 1000)}s elapsed · attempt ${status.progress?.attempt || 1}`);
        setRunProgress({ ...status.progress, terminal: status.status === 'completed' ? status.response?.workflow_status : status.status === 'failed' ? 'failed' : null });
        if (status.status === 'failed') throw new Error(status.error);
        if (status.status === 'completed') { data = status.response; break; }
      }
      setLastResponse(data);
      setSelectedTaskId(data.task_id || null);
      if (data.pending_approvals && data.pending_approvals.length > 0) {
        setPendingApprovals(data.pending_approvals);
      }
      fetchTaskHistory();
      setQuery('');
    } catch (err) {
      console.error('Agent chat error:', err);
      setError(`Failed to execute agent workflow: ${err.message}. Ensure all services are active via start_all.bat.`);
    } finally {
      setLoading(false);
    }
  };

  const handleDecisionSubmitted = (action, result) => {
    if (result.response) {
      setLastResponse(result.response);
      setPendingApprovals(result.response.pending_approvals || []);
      setRunProgress(current => current ? {
        ...current, terminal: result.response.workflow_status,
        stage: `Human review: ${result.response.workflow_status}`,
        next: result.response.requires_approval ? 'Review the revised result' : 'Run another query when ready',
      } : current);
      setReviewDeferred(false);
      fetchTaskHistory();
      return;
    }
    setPendingApprovals([]);
    if (lastResponse) {
      setLastResponse({
        ...lastResponse,
        final_response: `${lastResponse.final_response}\n\n---\n**Judicial Review Decision Recorded**: ${action.toUpperCase()}`
      });
    }
    fetchTaskHistory();
  };

  const handleAgentDocumentUpload = async (file, forceRerun = false) => {
    if (!file) return;
    setUploading(true); setError(''); setDuplicateUpload(null);
    if (!forceRerun) { setSourcePath(''); setUploadedName(''); }
    try {
      const form = new FormData();
      form.append('file', file);
      form.append('force_rerun', forceRerun ? 'true' : 'false');
      const res = await fetch(`${AGENTIC_API}/agent/documents`, { method: 'POST', body: form, signal: AbortSignal.timeout(30000) });
      const data = await res.json();
      if (res.status === 409) {
        const existing = data.detail || data;
        setDuplicateUpload({ ...existing, file });
        return;
      }
      if (!res.ok) throw new Error(data.detail || 'Upload failed');
      setSourcePath(data.file_path); setUploadedName(data.filename);
    } catch (err) { setError(typeof err.message === 'string' ? err.message : 'Upload failed'); }
    finally { setUploading(false); }
  };

  return (
    <div className={`min-h-screen flex flex-col transition-colors duration-300 ${darkMode ? 'bg-slate-900 text-white' : 'bg-gray-100 text-gray-900'}`}>
      <Header darkMode={darkMode} toggleDarkMode={toggleDarkMode} />

      <main className="app-page flex-grow">
        <ModuleBackButton className="mb-6" />
        <ModuleWorkspaceTabs moduleId="agentic" />
        <div className="flex justify-end mb-6">
          {/* Connected Modules Indicator */}
          {systemStatus && (
            <div className={`flex items-center gap-2 px-3 py-1.5 rounded-xl border text-xs font-mono ${
              darkMode ? 'bg-slate-800/80 border-slate-700 text-gray-300' : 'bg-white border-gray-200 text-gray-700'
            }`}>
              <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse"></span>
              <span>Model: {systemStatus.model_name}</span>
            </div>
          )}
        </div>

        {/* Error Alert if any */}
        {error && (
          <div className="p-4 mb-6 rounded-xl bg-red-100 dark:bg-red-950/60 border border-red-300 dark:border-red-800 text-red-800 dark:text-red-200 text-xs flex justify-between items-center">
            <span>{error}</span>
            <button onClick={() => setError('')} className="font-bold ml-4">✕</button>
          </div>
        )}

        {/* Architecture is available on demand without dominating the workflow. */}
        <div className={`mb-6 overflow-hidden rounded-2xl border ${darkMode ? 'bg-slate-800/80 border-slate-700' : 'bg-white border-slate-200 shadow-sm'}`}>
          <button
            type="button"
            onClick={() => setShowArchitecture(value => !value)}
            aria-expanded={showArchitecture}
            className="w-full min-h-16 px-5 py-4 flex items-center justify-between gap-4 text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-indigo-500"
          >
            <span className="flex min-w-0 items-center gap-3">
              <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${darkMode ? 'bg-indigo-500/15 text-indigo-300' : 'bg-indigo-50 text-indigo-600'}`}>
                <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><circle cx="12" cy="5" r="2.5"/><circle cx="5" cy="18" r="2.5"/><circle cx="19" cy="18" r="2.5"/><path d="M10.8 7.2 6.3 15.8M13.2 7.2l4.5 8.6M7.5 18h9"/></svg>
              </span>
              <span className="min-w-0">
                <span className="block text-sm font-bold">Agent architecture</span>
                <span className={`block truncate text-xs ${darkMode ? 'text-slate-400' : 'text-slate-500'}`}>See specialists, evidence services and the human review gate</span>
              </span>
            </span>
            <span className="flex shrink-0 items-center gap-3">
              <span className={`hidden rounded-full px-3 py-1 text-xs font-semibold sm:inline-flex ${darkMode ? 'bg-slate-700 text-slate-300' : 'bg-slate-100 text-slate-600'}`}>{(loading ? runProgress?.agents : lastResponse?.planned_agents)?.length || 0} selected</span>
              <svg className={`h-5 w-5 transition-transform motion-reduce:transition-none ${showArchitecture ? 'rotate-180' : ''}`} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path strokeLinecap="round" strokeLinejoin="round" d="m6 9 6 6 6-6"/></svg>
            </span>
          </button>
          {showArchitecture && <div className="border-t border-slate-200 p-3 dark:border-slate-700 sm:p-5">
            <AgentNetworkGraph
              activeAgents={loading ? (runProgress?.agents || []) : lastResponse?.planned_agents || []}
              steps={lastResponse?.execution_steps || []}
              currentStep={loading && runProgress?.active_agent ? { agent_name: runProgress.active_agent } : null}
              darkMode={darkMode}
              requiresApproval={pendingApprovals.length > 0}
            />
          </div>}
        </div>

        {reuseNotice && <div role="status" className={`mb-6 flex items-start gap-3 rounded-xl border px-4 py-3 text-sm ${darkMode ? 'border-emerald-800 bg-emerald-950/30 text-emerald-200' : 'border-emerald-200 bg-emerald-50 text-emerald-800'}`}><span aria-hidden="true">✓</span><span>{reuseNotice}</span></div>}

        {/* Preset Multi-Agent Workflows */}
        <PresetWorkflows
          onSelectWorkflow={(promptText) => {
            setQuery(promptText);
            handleSendQuery(promptText);
          }}
          darkMode={darkMode}
          loading={loading}
        />

        {/* Judicial workflow composer */}
        <section className={`mb-8 overflow-hidden rounded-2xl border ${darkMode ? 'border-slate-700 bg-slate-800/90' : 'border-slate-200 bg-white shadow-lg shadow-slate-200/50'}`}>
          <div className={`flex flex-col gap-4 border-b px-5 py-5 sm:flex-row sm:items-center sm:justify-between sm:px-6 ${darkMode ? 'border-slate-700' : 'border-slate-100'}`}>
            <div className="flex items-start gap-3">
              <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${darkMode ? 'bg-indigo-500/15 text-indigo-300' : 'bg-indigo-50 text-indigo-600'}`}>
                <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H10l-5 4v-4.5A2.5 2.5 0 0 1 4 13.5z"/><path d="M8 8h8M8 11.5h5"/></svg>
              </span>
              <div>
                <h2 className="text-base font-bold sm:text-lg">Start a judicial workflow</h2>
                <p className={`mt-1 max-w-2xl text-xs leading-relaxed sm:text-sm ${darkMode ? 'text-slate-400' : 'text-slate-500'}`}>Ask a legal question or name a judgment. The system selects specialists and searches verified sources automatically.</p>
              </div>
            </div>
            <span className={`inline-flex w-fit items-center gap-2 rounded-full px-3 py-1.5 text-xs font-semibold ${darkMode ? 'bg-emerald-950/50 text-emerald-300' : 'bg-emerald-50 text-emerald-700'}`}><span className="h-2 w-2 rounded-full bg-emerald-500"/>Human review enabled</span>
          </div>

          <div className="space-y-5 p-5 sm:p-6">
            <div className="flex flex-wrap items-center gap-2">
              <span className={`mr-1 text-xs font-semibold uppercase tracking-wider ${darkMode ? 'text-slate-400' : 'text-slate-500'}`}>Quick prompts</span>
              <button type="button" disabled={loading || uploading} onClick={() => setQuery('Summarize this document in four concise English points. Use only the document and provide source-page evidence.')} className={`min-h-10 rounded-full border px-4 text-xs font-semibold transition-colors ${darkMode ? 'border-slate-600 hover:border-indigo-500 hover:bg-slate-700' : 'border-slate-200 hover:border-indigo-300 hover:bg-indigo-50'}`}>Summarize PDF</button>
              <button type="button" disabled={loading || uploading} onClick={() => setQuery('List the main people or organizations and important dates explicitly mentioned in this document, with source-page evidence.')} className={`min-h-10 rounded-full border px-4 text-xs font-semibold transition-colors ${darkMode ? 'border-slate-600 hover:border-indigo-500 hover:bg-slate-700' : 'border-slate-200 hover:border-indigo-300 hover:bg-indigo-50'}`}>People &amp; dates</button>
            </div>

            <div className={`rounded-2xl border p-2 transition-colors focus-within:ring-2 focus-within:ring-indigo-500/30 ${darkMode ? 'border-slate-600 bg-slate-900/70 focus-within:border-indigo-500' : 'border-slate-200 bg-slate-50/70 focus-within:border-indigo-400 focus-within:bg-white'}`}>
              <label htmlFor="agentic-query" className="sr-only">Judicial request</label>
              <textarea id="agentic-query" value={query} onChange={(e) => setQuery(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSendQuery(); } }} rows={5} placeholder="Describe the legal question, judgment, statute, or evidence you want the agents to examine…" className={`w-full resize-y bg-transparent px-3 py-3 text-sm leading-relaxed outline-none ${darkMode ? 'text-white placeholder-slate-500' : 'text-slate-900 placeholder-slate-400'}`} />
              <div className={`flex flex-col gap-3 border-t px-2 pt-3 sm:flex-row sm:items-center sm:justify-between ${darkMode ? 'border-slate-700' : 'border-slate-200'}`}>
                <div className="flex flex-wrap items-center gap-2">
                  <label className={`inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-xl border px-3 text-xs font-semibold ${darkMode ? 'border-slate-600 hover:bg-slate-800' : 'border-slate-200 bg-white hover:bg-slate-50'}`}>
                    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path strokeLinecap="round" d="M12 16V4m0 0L8 8m4-4 4 4M5 15v4h14v-4"/></svg>
                    {uploading ? 'Uploading…' : 'Attach PDF'}
                    <input type="file" accept=".pdf,application/pdf" disabled={loading || uploading} className="sr-only" onChange={async e => handleAgentDocumentUpload(e.target.files?.[0])} />
                  </label>
                  <button type="button" onClick={() => setShowSourceOptions(value => !value)} aria-expanded={showSourceOptions} className={`min-h-11 rounded-xl px-3 text-xs font-semibold ${darkMode ? 'text-slate-300 hover:bg-slate-800' : 'text-slate-600 hover:bg-slate-100'}`}>Advanced source {showSourceOptions ? '−' : '+'}</button>
                </div>
                <button type="button" onClick={() => handleSendQuery()} disabled={loading || uploading || !query.trim()} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-indigo-600 px-6 text-sm font-bold text-white shadow-md shadow-indigo-600/20 transition-colors hover:bg-indigo-700 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-500 disabled:shadow-none dark:disabled:bg-slate-700">
                  {loading ? <><span className="h-4 w-4 animate-spin rounded-full border-2 border-white/30 border-t-white motion-reduce:animate-none"/>Coordinating…</> : <>Run workflow <span aria-hidden="true">→</span></>}
                </button>
              </div>
            </div>

            {sourcePath && <div className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3 text-sm ${darkMode ? 'border-indigo-800 bg-indigo-950/30' : 'border-indigo-200 bg-indigo-50'}`}><span className="min-w-0 truncate"><strong>PDF source:</strong> {uploadedName || sourcePath}</span><button type="button" disabled={loading || uploading} onClick={() => { setSourcePath(''); setUploadedName(''); }} className="min-h-10 rounded-lg px-3 text-xs font-bold text-indigo-700 hover:bg-indigo-100 dark:text-indigo-300 dark:hover:bg-indigo-950">Remove</button></div>}
            {showSourceOptions && <div className={`rounded-xl border p-4 ${darkMode ? 'border-slate-700 bg-slate-900/40' : 'border-slate-200 bg-slate-50'}`}><label className="mb-2 block text-xs font-semibold" htmlFor="workspace-pdf-path">Existing workspace PDF path</label><input id="workspace-pdf-path" disabled={loading || uploading} value={sourcePath} onChange={e => { setSourcePath(e.target.value); setUploadedName(''); }} placeholder="D:\\path\\to\\judgment.pdf" className={`min-h-11 w-full rounded-xl border px-3 text-sm outline-none focus:ring-2 focus:ring-indigo-500/30 ${darkMode ? 'border-slate-600 bg-slate-900 text-white' : 'border-slate-200 bg-white text-slate-900'}`}/><p className={`mt-2 text-xs ${darkMode ? 'text-slate-500' : 'text-slate-500'}`}>Without a PDF, the agents search the knowledge base, Indian Kanoon and official web sources.</p></div>}
            {duplicateUpload && <div className={`rounded-xl border p-4 ${darkMode ? 'border-amber-700 bg-amber-950/30' : 'border-amber-300 bg-amber-50'}`}><p className="font-bold text-sm">Document already uploaded</p><p className="text-xs mt-1">Use the existing copy or replace it and run again.</p><div className="flex flex-wrap gap-2 mt-3"><button type="button" onClick={() => { setSourcePath(duplicateUpload.file_path); setUploadedName(duplicateUpload.filename); setDuplicateUpload(null); }} className="app-button min-h-10">Use existing</button><button type="button" onClick={() => handleAgentDocumentUpload(duplicateUpload.file, true)} className="min-h-10 rounded-lg border px-3 text-xs font-bold">Replace file</button></div></div>}
            <p className={`text-xs ${darkMode ? 'text-slate-500' : 'text-slate-400'}`}>Enter to run · Shift+Enter for a new line · Identical completed requests reuse the existing result.</p>
          </div>
        </section>

        <section className={`mb-8 rounded-2xl border p-5 sm:p-6 ${darkMode ? 'border-slate-700 bg-slate-800/80' : 'border-slate-200 bg-white shadow-sm'}`}>
            <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
              <div>
                <h2 className="text-base font-bold">Workflow history &amp; review</h2>
                <p className={`mt-1 text-xs ${darkMode ? 'text-slate-400' : 'text-slate-500'}`}>Open any previous report and see whether it is pending, approved or rejected.</p>
              </div>
              <button type="button" onClick={fetchTaskHistory} className={`min-h-10 rounded-lg px-3 text-xs font-semibold ${darkMode ? 'hover:bg-slate-700' : 'hover:bg-slate-100'}`}>Refresh</button>
            </div>
            <div className="mt-4 flex flex-wrap gap-2" aria-label="Filter workflow history by review status">
              {historyStatuses.map(([value, label]) => <button type="button" key={value} aria-pressed={historyStatus === value} onClick={() => setHistoryStatus(value)} className={`min-h-10 rounded-full border px-4 text-xs font-bold ${historyStatus === value ? 'border-indigo-600 bg-indigo-600 text-white' : darkMode ? 'border-slate-600 text-slate-300 hover:bg-slate-700' : 'border-slate-200 text-slate-600 hover:bg-slate-50'}`}>{label} <span className="ml-1 opacity-80">{historyCounts[value] || 0}</span></button>)}
            </div>
            <label className="mt-4 block"><span className="sr-only">Search workflow history</span><input type="search" value={historyQuery} onChange={(event) => setHistoryQuery(event.target.value)} placeholder="Search requests or report content…" className={`min-h-11 w-full rounded-xl border px-4 text-sm outline-none focus:ring-2 focus:ring-indigo-500/30 ${darkMode ? 'border-slate-600 bg-slate-900 text-white' : 'border-slate-200 bg-slate-50'}`}/></label>
            <div className="mt-4 max-h-96 space-y-2 overflow-y-auto pr-1">
              {visibleHistory.map((task) => {
                const status = task.workflow_status || 'awaiting_review';
                const statusClass = status === 'approved'
                  ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300'
                  : status === 'rejected'
                    ? 'bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300'
                    : 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300';
                const title = task.request || task.final_response || 'Generated legal report';
                const preview = String(task.final_response || '').replace(/^#{1,3}\s+/gm, '').replace(/\s+/g, ' ').trim();
                const isSelected = selectedTaskId === task.task_id;
                return <button key={task.task_id} type="button" aria-pressed={isSelected} onClick={() => { setSelectedTaskId(task.task_id); setLastResponse(task); setPendingApprovals(task.pending_approvals || []); setReviewDeferred(false); setActiveTab('report'); }} className={`w-full rounded-xl border p-4 text-left transition-all focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 ${isSelected ? darkMode ? 'border-indigo-400 bg-indigo-950/50 ring-2 ring-indigo-500/40' : 'border-indigo-500 bg-indigo-50 ring-2 ring-indigo-100' : darkMode ? 'border-slate-700 hover:bg-slate-700/70' : 'border-slate-200 hover:bg-slate-50'}`}>
                  <span className="flex items-start justify-between gap-3">
                    <span className="min-w-0">
                      <span className="flex items-center gap-2 text-sm font-semibold">
                        <span className="line-clamp-2">{title}</span>
                        {isSelected && <span className="shrink-0 rounded-full bg-indigo-600 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-white">Selected</span>}
                      </span>
                      <span className={`mt-1 block truncate text-xs ${darkMode ? 'text-slate-400' : 'text-slate-500'}`}>{preview || 'No report content saved'}</span>
                      <span className={`mt-2 block text-[11px] ${darkMode ? 'text-slate-500' : 'text-slate-400'}`}>{task.timestamp ? new Date(task.timestamp).toLocaleString() : `Task ${task.task_id?.slice(0, 8)}`} · {(task.report_kind || 'legal answer').replaceAll('_', ' ')}</span>
                    </span>
                    <span className={`shrink-0 rounded-full px-2.5 py-1 text-[11px] font-bold capitalize ${statusClass}`}>{status === 'awaiting_review' ? 'Pending' : status}</span>
                  </span>
                </button>;
              })}
              {!visibleHistory.length && <div className={`rounded-xl border border-dashed p-6 text-center text-sm ${darkMode ? 'border-slate-700 text-slate-400' : 'border-slate-200 text-slate-500'}`}>{taskHistory.length ? 'No workflows match this filter.' : 'No workflows have been run yet.'}</div>}
            </div>
          </section>

        {runProgress && <WorkflowProgress progress={runProgress} loading={loading} error={error} elapsedText={progress} darkMode={darkMode} />}

        {/* Results Panel */}
        {lastResponse && (
          <div className={`rounded-2xl border overflow-hidden mb-12 ${
            darkMode ? 'bg-slate-800/90 border-slate-700' : 'bg-white border-gray-200 shadow-2xl'
          }`}>
            {/* Results Header Tabs */}
            <div className="p-4 border-b border-gray-200 dark:border-slate-700 flex flex-wrap items-center justify-between gap-4">
              <div className="flex gap-2">
                <button
                  onClick={() => setActiveTab('report')}
                  className={`px-4 py-2 rounded-xl text-xs font-bold transition-all ${
                    activeTab === 'report'
                      ? 'bg-indigo-600 text-white shadow'
                      : darkMode ? 'text-gray-400 hover:text-white' : 'text-gray-600 hover:text-gray-900'
                  }`}
                >
                  AI Answer
                </button>
                <button
                  onClick={() => setActiveTab('trace')}
                  className={`px-4 py-2 rounded-xl text-xs font-bold transition-all ${
                    activeTab === 'trace'
                      ? 'bg-indigo-600 text-white shadow'
                      : darkMode ? 'text-gray-400 hover:text-white' : 'text-gray-600 hover:text-gray-900'
                  }`}
                >
                  Activity ({lastResponse.execution_steps?.length || 0})
                </button>
              </div>

              <div className="flex items-center gap-3 text-xs">
                <span className="font-mono text-gray-500">
                  Latency: {lastResponse.latency_seconds}s
                </span>
                <span className="text-[11px] px-2.5 py-1 rounded-full bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300 font-semibold">
                  Intent: {lastResponse.user_intent}
                </span>
              </div>
            </div>

            {/* Tab 1: Synthesized Report */}
            {activeTab === 'report' && (
              <div className="p-6">
                <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <p className={`text-[11px] font-bold uppercase tracking-wider ${darkMode ? 'text-indigo-300' : 'text-indigo-600'}`}>{selectedTaskId ? 'Selected workflow' : 'Current workflow'}</p>
                    <h2 className="mt-1 text-lg font-bold">Generated answer</h2>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`rounded-full px-3 py-1 text-xs font-bold capitalize ${lastResponse.workflow_status === 'approved' ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300' : lastResponse.workflow_status === 'rejected' || lastResponse.workflow_status === 'blocked' ? 'bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300' : 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300'}`}>{lastResponse.workflow_status === 'awaiting_review' ? 'Pending review' : lastResponse.workflow_status || 'Draft'}</span>
                    {lastResponse.request && <button type="button" disabled={loading || uploading} onClick={() => handleSendQuery(lastResponse.request, { forceRerun: true })} className="inline-flex min-h-10 items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 text-xs font-bold text-white shadow-sm transition-colors hover:bg-indigo-700 disabled:cursor-not-allowed disabled:bg-slate-400">
                      <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path strokeLinecap="round" strokeLinejoin="round" d="M20 11a8.1 8.1 0 1 0 2 5.3M20 4v7h-7"/></svg>
                      {loading ? 'Running…' : 'Run again'}
                    </button>}
                  </div>
                </div>
                <section className={`mb-6 rounded-xl border p-4 ${darkMode ? 'border-indigo-800 bg-indigo-950/25' : 'border-indigo-200 bg-indigo-50/70'}`} aria-labelledby="original-workflow-question">
                  <h3 id="original-workflow-question" className={`text-xs font-bold uppercase tracking-wider ${darkMode ? 'text-indigo-300' : 'text-indigo-700'}`}>Original question or task</h3>
                  <p className={`mt-2 whitespace-pre-wrap text-sm leading-6 ${darkMode ? 'text-slate-200' : 'text-slate-800'}`}>{lastResponse.request || 'The original question was not recorded for this older workflow.'}</p>
                </section>
                <section className={`mb-6 rounded-xl border p-4 ${darkMode ? 'border-slate-700 bg-slate-900/40' : 'border-slate-200 bg-white'}`} aria-labelledby="source-and-answer-audit">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div><h3 id="source-and-answer-audit" className="text-sm font-bold">Source access and answer checks</h3><p className={`mt-1 text-xs ${darkMode ? 'text-slate-400' : 'text-slate-500'}`}>Recorded execution evidence—not a claim based only on the generated answer.</p></div>
                    <button type="button" onClick={() => setActiveTab('trace')} className="min-h-10 rounded-lg px-3 text-xs font-bold text-indigo-600 hover:bg-indigo-50 dark:text-indigo-300 dark:hover:bg-slate-800">Open full activity</button>
                  </div>
                  <div className="mt-4 grid gap-3 lg:grid-cols-2">
                    <div className={`rounded-xl border p-4 ${selectedSource ? darkMode ? 'border-emerald-800 bg-emerald-950/20' : 'border-emerald-200 bg-emerald-50/60' : darkMode ? 'border-red-800 bg-red-950/20' : 'border-red-200 bg-red-50'}`}>
                      <p className="text-xs font-bold uppercase tracking-wider">Selected source</p>
                      <p className="mt-2 text-sm font-semibold">{selectedSource?.filename || 'No source was selected'}</p>
                      <p className={`mt-1 text-xs ${darkMode ? 'text-slate-400' : 'text-slate-600'}`}>{selectedSource ? `${selectedSource.origin?.replaceAll('_', ' ') || 'source'} · ${selectedSource.pages || '?'} stored page${selectedSource.pages === 1 ? '' : 's'}` : 'The workflow did not record readable supporting evidence.'}</p>
                      {selectedSource?.url && <a href={selectedSource.url} target="_blank" rel="noreferrer" className="mt-2 block break-all text-xs font-semibold text-indigo-600 underline dark:text-indigo-300">{selectedSource.url}</a>}
                      <p className={`mt-2 text-[11px] ${darkMode ? 'text-slate-500' : 'text-slate-500'}`}>{sourceAccessLog.filter((entry) => entry.status === 'accessed').length} successful source access record(s) · {sourceAccessLog.filter((entry) => entry.status === 'failed').length} failed</p>
                    </div>
                    <div className={`rounded-xl border p-4 ${darkMode ? 'border-slate-700 bg-slate-900/50' : 'border-slate-200 bg-slate-50'}`}>
                      <p className="text-xs font-bold uppercase tracking-wider">Requested-content check</p>
                      {answerChecks.length ? <ul className="mt-2 space-y-2">{answerChecks.map((check) => <li key={check.key} className="flex items-start gap-2 text-xs"><span className={`mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full font-bold ${check.passed ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300' : 'bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300'}`}>{check.passed ? '✓' : '!'}</span><span><strong>{check.label}:</strong> {check.detail}</span></li>)}</ul> : <p className={`mt-2 text-xs ${darkMode ? 'text-slate-400' : 'text-slate-500'}`}>This older run has no recorded answer checklist. Run it again to generate one.</p>}
                    </div>
                  </div>
                </section>
                <StructuredAgentReport text={lastResponse.final_response} darkMode={darkMode}/>

                {pendingApprovals.length > 0 && !reviewDeferred && (
                  <HumanApprovalModal pendingApprovals={pendingApprovals} onDecisionSubmitted={handleDecisionSubmitted} onLeavePending={() => { setReviewDeferred(true); fetchTaskHistory(); }} darkMode={darkMode} />
                )}
                {pendingApprovals.length > 0 && reviewDeferred && (
                  <div className={`mt-6 flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3 ${darkMode ? 'border-amber-800 bg-amber-950/20' : 'border-amber-200 bg-amber-50'}`}><span className="text-sm font-semibold">This answer remains pending in history.</span><button type="button" onClick={() => setReviewDeferred(false)} className="min-h-10 rounded-lg px-3 text-xs font-bold text-indigo-600 hover:bg-indigo-50 dark:text-indigo-300 dark:hover:bg-slate-800">Review now</button></div>
                )}

                {/* Direct Cross-Module Launchers */}
                <div className="mt-8 pt-6 border-t border-gray-200 dark:border-slate-700">
                  <h4 className="text-xs font-bold uppercase tracking-wider mb-3 text-gray-500 dark:text-gray-400">
                    🔗 Open in Underlying Modules
                  </h4>
                  <div className="flex flex-wrap gap-2 text-xs">
                    <button
                      onClick={() => navigate('/core')}
                      className={`px-3 py-1.5 rounded-lg border transition-all ${
                        darkMode ? 'bg-slate-700 hover:bg-slate-600 text-white border-slate-600' : 'bg-gray-100 hover:bg-gray-200 text-gray-800 border-gray-300'
                      }`}
                    >
                      Case Comprehension (8000) ➜
                    </button>
                    <button
                      onClick={() => navigate('/reference')}
                      className={`px-3 py-1.5 rounded-lg border transition-all ${
                        darkMode ? 'bg-slate-700 hover:bg-slate-600 text-white border-slate-600' : 'bg-gray-100 hover:bg-gray-200 text-gray-800 border-gray-300'
                      }`}
                    >
                      Document Reference (8001) ➜
                    </button>
                    <button
                      onClick={() => navigate('/legal-qa')}
                      className={`px-3 py-1.5 rounded-lg border transition-all ${
                        darkMode ? 'bg-slate-700 hover:bg-slate-600 text-white border-slate-600' : 'bg-gray-100 hover:bg-gray-200 text-gray-800 border-gray-300'
                      }`}
                    >
                      Legal QA System (8002) ➜
                    </button>
                    <button
                      onClick={() => navigate('/summary-extractor')}
                      className={`px-3 py-1.5 rounded-lg border transition-all ${
                        darkMode ? 'bg-slate-700 hover:bg-slate-600 text-white border-slate-600' : 'bg-gray-100 hover:bg-gray-200 text-gray-800 border-gray-300'
                      }`}
                    >
                      Summary Extractor (8003) ➜
                    </button>
                    <button
                      onClick={() => navigate('/document-retrieval')}
                      className={`px-3 py-1.5 rounded-lg border transition-all ${
                        darkMode ? 'bg-slate-700 hover:bg-slate-600 text-white border-slate-600' : 'bg-gray-100 hover:bg-gray-200 text-gray-800 border-gray-300'
                      }`}
                    >
                      Document Retrieval (8004) ➜
                    </button>
                  </div>
                </div>
              </div>
            )}

            {/* Tab 2: Agent Thought Trace */}
            {activeTab === 'trace' && (
              <div className="p-6">
                <AgentThoughtTrace
                  steps={lastResponse.execution_steps || []}
                  messages={lastResponse.agent_messages || []}
                  darkMode={darkMode}
                />
              </div>
            )}
          </div>
        )}
      </main>

      <Footer darkMode={darkMode} />
    </div>
  );
}

