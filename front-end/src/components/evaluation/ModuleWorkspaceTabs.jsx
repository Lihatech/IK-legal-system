import { Link } from 'react-router-dom';
import { EVALUATION_MODULES, evaluationPath } from '../../config/evaluationModules';
import './ModuleWorkspaceTabs.css';

export default function ModuleWorkspaceTabs({ moduleId, active = 'workspace', className = '' }) {
  const config = EVALUATION_MODULES[moduleId];
  if (!config) return null;

  return (
    <nav className={`module-workspace-tabs ${className}`.trim()} aria-label={`${config.label} workspace sections`}>
      <Link className={`module-workspace-tab ${active === 'workspace' ? 'is-active' : ''}`} to={config.workspacePath} aria-current={active === 'workspace' ? 'page' : undefined}>
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" aria-hidden="true"><path d="M4 5h16v14H4zM4 9h16" strokeWidth="1.8" strokeLinejoin="round" /></svg>
        Workspace
      </Link>
      <Link className={`module-workspace-tab ${active === 'evaluation' ? 'is-active' : ''}`} to={evaluationPath(moduleId)} aria-current={active === 'evaluation' ? 'page' : undefined}>
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" aria-hidden="true"><path d="M4 19V9m6 10V5m6 14v-7m4 7H2" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
        Evaluation
      </Link>
    </nav>
  );
}
