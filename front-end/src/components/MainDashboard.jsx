import { useState, useEffect, useRef } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import axios from 'axios';
import { CaseList } from './dashboard/CaseList';
import { CaseDetails } from './dashboard/CaseDetails';
import { UploadSection } from './dashboard/UploadSection';
import Header from './dashboard/Header';
import ModuleBackButton from './dashboard/ModuleBackButton';
import ModuleWorkspaceTabs from './evaluation/ModuleWorkspaceTabs';
import Footer from './dashboard/Footer';
import Notification from './dashboard/Notification';
import SourceFinder from './sources/SourceFinder';

function MainDashboard() {
  const [isProcessing, setIsProcessing] = useState(false);
  const [cases, setCases] = useState([]);
  const [selectedCase, setSelectedCase] = useState(null);
  const [caseDetails, setCaseDetails] = useState(null);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [error, setError] = useState(null);
  const [notification, setNotification] = useState(null);
  const [duplicateUpload, setDuplicateUpload] = useState(null);
  const [darkMode, setDarkMode] = useState(false);
  const [loadedCaseDetails, setLoadedCaseDetails] = useState({});
  const [ikApiToken, setIkApiToken] = useState('');
  const fileInputRef = useRef(null);
  
  const location = useLocation();
  const navigate = useNavigate();
  
  const API_BASE = 'http://localhost:8000/api';  // Changed from 5000 to 8000

  const dismissNotification = () => {
    setNotification(null);
  };

  const toggleDarkMode = () => {
    const newDarkMode = !darkMode;
    setDarkMode(newDarkMode);
    localStorage.setItem('darkMode', newDarkMode ? 'true' : 'false');
  };
  
  const saveApiToken = () => {
    if (ikApiToken) {
      localStorage.setItem('ikApiToken', ikApiToken);
      setNotification({
        type: 'success',
        message: 'API token saved successfully',
        title: 'Token Saved'
      });
    }
  };

  const fetchCases = async () => {
    try {
      setError(null);
      const response = await axios.get(`${API_BASE}/cases`);
      if (response.data && Array.isArray(response.data)) {
        setCases(response.data);
      } else {
        console.error('Unexpected response format:', response.data);
        setError('Received invalid data format from server');
      }
    } catch (err) {
      setError('Failed to fetch cases. Please try again later.');
      console.error('Error fetching cases:', err);
    }
  };

  const fetchCaseDetails = async (caseFile, isActive = true) => {
    try {
      const response = await axios.get(`${API_BASE}/case/${caseFile}`);
      
      if (isActive) {
        setCaseDetails(response.data);
      }
      
      if (response.data.Confidence) {
        const confidenceValues = Object.values(response.data.Confidence);
        const averageConfidence = Math.round(
          confidenceValues.reduce((sum, value) => sum + value, 0) / confidenceValues.length
        );
        
        setLoadedCaseDetails(prev => ({
          ...prev,
          [caseFile]: {
            ...response.data,
            averageConfidence
          }
        }));
      }
    } catch (err) {
      setError('Failed to fetch case details. Please try again later.');
      console.error('Error fetching case details:', err);
    }
  };

  const handleFileUpload = async (event, forceRerun = false) => {
    const file = event?.target?.files?.[0] || event;
    if (!file) return;

    setIsProcessing(true);
    setError(null);
    setUploadProgress(0);

    const formData = new FormData();
    formData.append('file', file);
    formData.append('force_rerun', forceRerun ? 'true' : 'false');

    try {
      const response = await axios.post(`${API_BASE}/upload`, formData, {
        onUploadProgress: (progressEvent) => {
          const percentCompleted = Math.round((progressEvent.loaded * 100) / progressEvent.total);
          setUploadProgress(percentCompleted);
        },
      });

      if (response.data.success) {
        const alreadyAnalyzedCases = response.data.cases.filter(c => c.status === "already analyzed");
        
        if (alreadyAnalyzedCases.length > 0) {
          setDuplicateUpload({ ...alreadyAnalyzedCases[0], fileObject: file });
        } else {
          setDuplicateUpload(null);
          setNotification({
            type: 'success',
            message: response.data.cases[0]?.status === 'reanalyzed' ? 'Judgment analyzed again successfully!' : 'Judgment successfully analyzed!',
            title: response.data.cases[0]?.title || 'New Judgment'
          });
        }
        
        fetchCases();
      } else {
        setError(response.data.error || 'An error occurred during processing');
      }
    } catch (err) {
      setError(err.response?.data?.error || 'Failed to upload file');
      console.error('Upload error:', err);
    } finally {
      setIsProcessing(false);
      setUploadProgress(0);
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
    }
  };

  const handleSelectDocument = () => {
    fileInputRef.current.click();
  };

  const handleViewAllCases = () => {
    setSelectedCase(null);
    setCaseDetails(null);
  };

  const handleSelectCase = (caseItem) => {
    setSelectedCase(caseItem);
  };

  const handleDeleteCase = async (caseFile) => {
    if (window.confirm("Are you sure you want to delete this case? This action cannot be undone.")) {
      try {
        setError(null);
        const response = await axios.delete(`${API_BASE}/case/${caseFile}`);
        
        if (response.data.success) {
          setNotification({
            type: 'success',
            message: 'Case deleted successfully',
            title: 'Delete Successful'
          });
          
          if (selectedCase && selectedCase.file === caseFile) {
            setSelectedCase(null);
            setCaseDetails(null);
          }
          
          fetchCases();
        } else {
          setError(response.data.error || 'An error occurred during deletion');
        }
      } catch (err) {
        setError(err.response?.data?.error || 'Failed to delete case');
        console.error('Delete error:', err);
      }
    }
  };

  useEffect(() => {
    fetchCases();
    
    // Load dark mode preference from localStorage
    const savedDarkMode = localStorage.getItem('darkMode');
    if (savedDarkMode !== null) {
      setDarkMode(savedDarkMode === 'true');
    } else {
      const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
      setDarkMode(prefersDark);
      localStorage.setItem('darkMode', prefersDark ? 'true' : 'false');
    }
    
    // Load saved API token if available
    const savedToken = localStorage.getItem('ikApiToken');
    if (savedToken) {
      setIkApiToken(savedToken);
    }
  }, []);

  useEffect(() => {
    if (cases.length > 0) {
      const visibleCases = cases.slice(0, 5);
      visibleCases.forEach(caseItem => {
        fetchCaseDetails(caseItem.file, false);
      });
      
      if (cases.length > 5) {
        const remainingCases = cases.slice(5);
        setTimeout(() => {
          remainingCases.forEach((caseItem, index) => {
            setTimeout(() => {
              fetchCaseDetails(caseItem.file, false);
            }, index * 300);
          });
        }, 2000);
      }
      
      // Auto-select case from navigation state if present
      if (location.state && location.state.selectedCaseFile) {
        const targetCase = cases.find(c => c.file === location.state.selectedCaseFile);
        if (targetCase && (!selectedCase || selectedCase.file !== targetCase.file)) {
          setSelectedCase(targetCase);
          // Clear the state so it doesn't re-trigger on refresh
          navigate(location.pathname, { replace: true, state: {} });
        }
      }
    }
  }, [cases, location.state, navigate, location.pathname]);

  useEffect(() => {
    if (selectedCase) {
      setCaseDetails(null); // Clear previous state to prevent flickering
      fetchCaseDetails(selectedCase.file, true);
    }
  }, [selectedCase]);

  return (
    <div className={`min-h-screen transition-colors duration-300 ${darkMode ? 'bg-slate-900 text-white' : 'bg-gradient-to-br from-gray-100 to-gray-200'}`}>
      <Header darkMode={darkMode} toggleDarkMode={toggleDarkMode} />

      <main className="app-page">
        <ModuleBackButton className="mb-6" />
        <ModuleWorkspaceTabs moduleId="case-comprehension" />
        {duplicateUpload && <div className={`mb-6 p-4 rounded-xl border ${darkMode ? 'bg-amber-950/30 border-amber-700' : 'bg-amber-50 border-amber-300'}`} role="alert"><p className="font-bold">Judgment already analyzed</p><p className="text-sm mt-1">{duplicateUpload.title}</p><div className="flex gap-2 mt-3"><button type="button" className="app-button" onClick={() => { const existing = cases.find(item => item.file === duplicateUpload.file); if (existing) setSelectedCase(existing); setDuplicateUpload(null); }}>View existing</button><button type="button" className="px-4 py-2 rounded-lg border text-sm font-bold" onClick={() => handleFileUpload(duplicateUpload.fileObject, true)}>Run again</button></div></div>}
        {notification && (
          <Notification 
            notification={notification} 
            dismissNotification={dismissNotification} 
            darkMode={darkMode} 
          />
        )}
        
        <SourceFinder darkMode={darkMode} purpose="complete judgment for case analysis" actionLabel="Analyze this judgment" disabled={isProcessing}
          onUse={async source => {
            setIsProcessing(true); setError(null);
            try {
              const response = await axios.post(API_BASE + '/analyze-source', {source_id:source.id});
              await fetchCases();
              const saved = response.data.cases?.[0];
              if (saved) { setSelectedCase(saved); await fetchCaseDetails(saved.file); }
            } finally { setIsProcessing(false); }
          }} />
        {/* Unified Search Link */}
        <div className="mb-8 flex flex-wrap gap-4">
          <Link 
            to="/search"
            className={`px-4 py-2 rounded-lg ${darkMode ? 'bg-purple-800 hover:bg-purple-700 text-white' : 'bg-purple-100 hover:bg-purple-200 text-purple-700'} transition-colors flex items-center gap-2 shadow-sm`}
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
            </svg>
            Legal Search
          </Link>
        </div>

        <div className="grid lg:grid-cols-5 gap-8">
          <div className="lg:col-span-2 space-y-6">
            <UploadSection 
              darkMode={darkMode}
              isProcessing={isProcessing}
              uploadProgress={uploadProgress}
              error={error}
              fileInputRef={fileInputRef}
              handleFileUpload={handleFileUpload}
              handleSelectDocument={handleSelectDocument}
            />

            <CaseList 
              darkMode={darkMode}
              cases={cases}
              selectedCase={selectedCase}
              loadedCaseDetails={loadedCaseDetails}
              handleSelectCase={handleSelectCase}
              handleDeleteCase={handleDeleteCase}
            />
          </div>

          <CaseDetails 
            darkMode={darkMode}
            selectedCase={selectedCase}
            caseDetails={caseDetails}
            cases={cases}
            loadedCaseDetails={loadedCaseDetails}
            handleSelectCase={handleSelectCase}
            handleViewAllCases={() => setSelectedCase(null)}
            handleDeleteCase={handleDeleteCase}
          />
        </div>
      </main>

      <Footer darkMode={darkMode} />
    </div>
  );
}

export default MainDashboard;

