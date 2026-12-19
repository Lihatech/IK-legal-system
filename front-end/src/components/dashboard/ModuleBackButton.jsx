import { Link } from 'react-router-dom';

export default function ModuleBackButton({ to = '/modules', label = 'Back to Modules', className = '' }) {
  return (
    <Link to={to} className={`module-back-button ${className}`.trim()}>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
        <path strokeLinecap="round" strokeLinejoin="round" d="M10 19 3 12m0 0 7-7m-7 7h18" />
      </svg>
      <span>{label}</span>
    </Link>
  );
}
