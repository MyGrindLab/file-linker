import React, { lazy, Suspense } from 'react';
import { BrowserRouter as Router, Routes, Route } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import Toast from './components/Toast';
import SiteFooter from './components/SiteFooter';
import HomePage from './pages/HomePage';
import './styles.css';

// The landing page ships in the main bundle; everything else loads on demand.
// ViewPage matters most: it brings in pdf.js.
const ViewPage = lazy(() => import('./pages/ViewPage'));
const LoginPage = lazy(() => import('./pages/LoginPage'));
const RegisterPage = lazy(() => import('./pages/RegisterPage'));
const AuthCallbackPage = lazy(() => import('./pages/AuthCallbackPage'));
const UpgradePage = lazy(() => import('./pages/UpgradePage'));
const SettingsPage = lazy(() => import('./pages/SettingsPage'));
const FilesPage = lazy(() => import('./pages/FilesPage'));
const TermsPage = lazy(() => import('./pages/TermsPage'));
const PrivacyPage = lazy(() => import('./pages/PrivacyPage'));

function App() {
  return (
    <AuthProvider>
      <Toast />
      <Router>
        <Suspense fallback={null}>
          <Routes>
            <Route path="/" element={<HomePage />} />
            <Route path="/view/:filename" element={<ViewPage />} />
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route path="/auth/callback" element={<AuthCallbackPage />} />
            <Route path="/upgrade" element={<UpgradePage />} />
            <Route path="/pricing" element={<UpgradePage />} />
            <Route path="/files" element={<FilesPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/terms" element={<TermsPage />} />
            <Route path="/privacy" element={<PrivacyPage />} />
          </Routes>
          {/* Inside Suspense so it doesn't flash at the top while a page chunk loads. */}
          <SiteFooter />
        </Suspense>
      </Router>
    </AuthProvider>
  );
}

export default App;
