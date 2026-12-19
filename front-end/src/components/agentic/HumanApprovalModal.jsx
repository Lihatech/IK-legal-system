import React, { useState } from 'react';
import { AGENTIC_API } from '../../config/api';

export default function HumanApprovalModal({ pendingApprovals = [], onDecisionSubmitted, onLeavePending, darkMode = false }) {
  const [feedback, setFeedback] = useState('');
  const [submitting, setSubmitting] = useState(false);

  if (!pendingApprovals || pendingApprovals.length === 0) return null;

  const current = pendingApprovals[0];

  const handleDecision = async (action) => {
    if (!current) return;
    setSubmitting(true);
    try {
      const resp = await fetch(`${AGENTIC_API}/agent/review`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          task_id: current.task_id,
          step_id: current.step_id,
          action: action,
          feedback: feedback
        })
      });
      const data = await resp.json();
      if (!resp.ok || !data.success) {
        window.alert(data.detail || data.error || 'Review was not accepted');
        return;
      }
      if (onDecisionSubmitted) {
        onDecisionSubmitted(action, data);
      }
      setFeedback('');
    } catch (err) {
      console.error('Human review submission error:', err);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className={`mt-6 rounded-2xl border p-5 sm:p-6 ${
      darkMode ? 'bg-slate-900/70 border-slate-700 text-white' : 'bg-slate-50/80 border-slate-200 text-gray-900'
    }`}>
      <div className="flex flex-wrap items-center justify-between gap-3 pb-4 mb-4 border-b border-slate-200 dark:border-slate-700">
        <div className="flex items-center gap-3">
          <span className="grid h-10 w-10 place-items-center rounded-xl bg-indigo-600 text-white" aria-hidden="true">✓</span>
          <div>
            <h3 className="text-base font-bold">Human review</h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Review the generated answer. You can decide now or leave it pending in history.
            </p>
          </div>
        </div>
        <span className="px-3 py-1 rounded-full text-xs font-bold bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300">
          Pending review
        </span>
      </div>

      <div className="space-y-4 text-xs">
        <div>
          <label className="block text-xs font-semibold mb-2 text-gray-700 dark:text-gray-300">
            Review note (optional)
          </label>
          <textarea
            value={feedback}
            onChange={(e) => setFeedback(e.target.value)}
            rows={2}
            placeholder="Add a reason or internal note for this decision…"
            className={`w-full p-3 rounded-xl border text-sm focus:ring-2 focus:ring-indigo-500 outline-none ${
              darkMode ? 'bg-slate-800 border-slate-700 text-white placeholder-gray-500' : 'bg-white border-gray-300 placeholder-gray-400'
            }`}
          />
        </div>

        {/* Action Buttons */}
        <div className="flex flex-col-reverse gap-2 pt-2 sm:flex-row sm:items-center sm:justify-end">
          <button
            type="button"
            onClick={() => onLeavePending?.()}
            disabled={submitting}
            className="min-h-11 px-4 rounded-xl text-xs font-semibold border border-slate-300 text-slate-700 hover:bg-slate-100 dark:border-slate-600 dark:text-slate-300 dark:hover:bg-slate-800 transition-colors disabled:opacity-50"
          >
            Leave pending
          </button>
          <button
            onClick={() => handleDecision('reject')}
            disabled={submitting}
            className="min-h-11 px-4 rounded-xl text-xs font-semibold bg-red-100 text-red-700 hover:bg-red-200 dark:bg-red-950 dark:text-red-300 transition-colors disabled:opacity-50"
          >
            Reject answer
          </button>
          <button
            onClick={() => handleDecision('approve')}
            disabled={submitting}
            className="min-h-11 px-5 rounded-xl text-xs font-bold bg-emerald-600 text-white hover:bg-emerald-700 shadow-md transition-all disabled:opacity-50 flex items-center justify-center gap-1.5"
          >
            <span>Approve answer</span>
          </button>
        </div>
      </div>
    </div>
  );
}

