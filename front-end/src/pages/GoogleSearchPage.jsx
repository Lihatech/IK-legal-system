import { useState, useEffect } from 'react';
import { UnifiedSearch } from '../components/dashboard/UnifiedSearch';
import Header from '../components/dashboard/Header';
import ModuleBackButton from '../components/dashboard/ModuleBackButton';
import Footer from '../components/dashboard/Footer';

function GoogleSearchPage() {
  const [darkMode, setDarkMode] = useState(false);

  const toggleDarkMode = () => {
    const newDarkMode = !darkMode;
    setDarkMode(newDarkMode);
    localStorage.setItem('darkMode', newDarkMode ? 'true' : 'false');
  };

  useEffect(() => {
    // Load dark mode preference from localStorage
    const savedDarkMode = localStorage.getItem('darkMode');
    if (savedDarkMode !== null) {
      setDarkMode(savedDarkMode === 'true');
    } else {
      const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
      setDarkMode(prefersDark);
      localStorage.setItem('darkMode', prefersDark ? 'true' : 'false');
    }
  }, []);

  return (
    <div className={`min-h-screen transition-colors duration-300 ${darkMode ? 'bg-slate-900 text-white' : 'bg-gradient-to-br from-gray-100 to-gray-200'}`}>
      <Header darkMode={darkMode} toggleDarkMode={toggleDarkMode} />

      <main className="app-page">
        <ModuleBackButton className="mb-6" />
        <UnifiedSearch 
          darkMode={darkMode} 
          searchType="google"
        />
      </main>

      <Footer darkMode={darkMode} />
    </div>
  );
}

export default GoogleSearchPage;
