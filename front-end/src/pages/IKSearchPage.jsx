import { useState, useEffect } from 'react';
import { IKSearch } from '../components/dashboard/IKSearch';
import Header from '../components/dashboard/Header';
import ModuleBackButton from '../components/dashboard/ModuleBackButton';
import Footer from '../components/dashboard/Footer';
import Notification from '../components/dashboard/Notification';

const IKSearchPage = () => {
  const [darkMode, setDarkMode] = useState(false);
  const [notification, setNotification] = useState(null);

  const toggleDarkMode = () => {
    const newDarkMode = !darkMode;
    setDarkMode(newDarkMode);
    localStorage.setItem('darkMode', newDarkMode ? 'true' : 'false');
  };

  const dismissNotification = () => {
    setNotification(null);
  };

  const handleIkResultSelect = (document) => {
    setNotification({
      type: 'info',
      message: `Viewing document from Indian Kanoon`,
      title: document.title
    });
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
        {notification && (
          <Notification 
            notification={notification} 
            dismissNotification={dismissNotification} 
            darkMode={darkMode} 
          />
        )}
        
        <IKSearch 
          darkMode={darkMode} 
          onResultSelect={handleIkResultSelect} 
        />
      </main>
      
      <Footer darkMode={darkMode} />
    </div>
  );
};

export default IKSearchPage;
