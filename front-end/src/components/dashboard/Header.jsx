import { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';

const MODULES = {
  '/modules': ['Legal Intelligence Platform', 'Choose a workspace for research, analysis, and judicial operations'],
  '/core': ['Case Comprehension', 'Analyze facts, issues, precedents, and judicial reasoning'],
  '/legal-qa': ['Legal QA System', 'Question answering grounded in Supreme Court precedents'],
  '/summary-extractor': ['Summary Extractor', 'Structured legal summaries with multilingual support'],
  '/document-retrieval': ['Document Retrieval', 'Find and organize judicial documents from Indian Kanoon'],
  '/evaluation': ['Evaluation Dashboard', 'Monitor retrieval and answer quality across the platform'],
  '/agentic-assistant': ['Judicial Assistant', 'Coordinate research, analysis, summarization, and review'],
  '/reference': ['Document Reference System', 'Search and manage the legal document library'],
  '/core/search': ['Unified Legal Search', 'Search across connected legal sources'],
  '/core/ik-search': ['Indian Kanoon Search', 'Search judgments and statutes from Indian Kanoon'],
  '/core/google-search': ['Web Legal Search', 'Find supporting legal sources on the web'],
};

const findModule = (pathname) => {
  const key = Object.keys(MODULES).sort((a, b) => b.length - a.length)
    .find((route) => pathname === route || pathname.startsWith(`${route}/`));
  return MODULES[key] || ['Judicial Insight Engine', 'AI-powered legal research and case analysis'];
};

const Header = ({ darkMode, toggleDarkMode, title, subtitle, language, setLanguage, badge = 'Judicial Intelligence', hideTheme = false }) => {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [isLoggedIn, setIsLoggedIn] = useState(false);
  const [defaultTitle, defaultSubtitle] = findModule(pathname);

  useEffect(() => setIsLoggedIn(sessionStorage.getItem('isLoggedIn') === 'true'), []);

  const handleLogout = () => {
    sessionStorage.removeItem('isLoggedIn');
    setIsLoggedIn(false);
    navigate('/');
  };

  return (
    <header className="app-header">
      <div className="app-header__inner">
        <div className="app-brand">
          <div className="app-brand__mark" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
              <path d="m16 16 3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1Z" />
              <path d="m2 16 3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1Z" />
              <path d="M7 21h10M12 3v18M3 7h2c2 0 5-1 7-2 2 1 5 2 7 2h2" />
            </svg>
          </div>
          <div className="app-brand__copy">
            <div className="app-brand__title-row">
              <h1>{title || defaultTitle}</h1>
              <span className="app-badge">{badge}</span>
            </div>
            <p>{subtitle || defaultSubtitle}</p>
          </div>
        </div>

        <div className="app-header__actions">
          {language !== undefined && setLanguage && (
            <label className="header-select">
              <span className="sr-only">Answer language</span>
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a15 15 0 0 1 0 18M12 3a15 15 0 0 0 0 18"/></svg>
              <select value={language} onChange={(event) => setLanguage(event.target.value)}>
                <option value="en">English</option><option value="mr">मराठी</option><option value="hi">हिन्दी</option>
              </select>
            </label>
          )}
          {isLoggedIn && <button type="button" onClick={handleLogout} className="header-control header-control--label"><span>Log out</span></button>}
          {!hideTheme && <button type="button" onClick={toggleDarkMode} className="header-control" title={darkMode ? 'Switch to light mode' : 'Switch to dark mode'} aria-label={darkMode ? 'Switch to light mode' : 'Switch to dark mode'}>
            {darkMode ? (
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42"/></svg>
            ) : (
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M20.5 14.2A8.5 8.5 0 0 1 9.8 3.5 8.5 8.5 0 1 0 20.5 14.2Z"/></svg>
            )}
          </button>}
          <div className="app-avatar" title="User account">U</div>
        </div>
      </div>
    </header>
  );
};

export default Header;
