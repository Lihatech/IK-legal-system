import { useState, useEffect } from 'react';
import Header from '../components/dashboard/Header';
import ModuleBackButton from '../components/dashboard/ModuleBackButton';
import ModuleWorkspaceTabs from '../components/evaluation/ModuleWorkspaceTabs';
import Footer from '../components/dashboard/Footer';
import { DOC_RETRIEVAL_API } from '../config/api';
import SourceFinder from '../components/sources/SourceFinder';

function DocumentRetrievalPage() {
  const [darkMode, setDarkMode] = useState(false);

  useEffect(() => {
    const savedDarkMode = localStorage.getItem('darkMode');
    if (savedDarkMode !== null) {
      setDarkMode(savedDarkMode === 'true');
    } else {
      const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
      setDarkMode(prefersDark);
    }
  }, []);

  const toggleDarkMode = () => {
    const newDarkMode = !darkMode;
    setDarkMode(newDarkMode);
    localStorage.setItem('darkMode', newDarkMode ? 'true' : 'false');
  };

  return (
    <div className={`min-h-screen flex flex-col transition-colors duration-300 ${darkMode ? 'bg-slate-900 text-white' : 'bg-gray-50 text-gray-800'}`}>
      <Header darkMode={darkMode} toggleDarkMode={toggleDarkMode} />
      
      <main className="flex-grow w-full flex flex-col">
        <div className="module-back-row"><ModuleBackButton /></div>
        <div className="module-back-row"><ModuleWorkspaceTabs moduleId="document-retrieval" /></div>
        <div className="app-page"><SourceFinder darkMode={darkMode} purpose="complete judgment for document acquisition" /></div>
        <div className="flex-grow w-full">
          <iframe 
            src={`${DOC_RETRIEVAL_API}?theme=${darkMode ? 'dark' : 'light'}`}
            title="Document Retrieval System"
            className="w-full h-full min-h-[calc(100vh-140px)] border-0"
            allowFullScreen
          />
        </div>
      </main>

      <Footer darkMode={darkMode} />
    </div>
  );
}

export default DocumentRetrievalPage;
