import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter, Route, Routes } from 'react-router-dom';
import '@fontsource/inter/400.css';
import '@fontsource/inter/600.css';
import '@fontsource/inter/700.css';
import './styles/tokens.css';
import './styles/app.css';
import './styles/lms.css';
import './styles/admin.css';
import './styles/sidebar.css';
import './styles/engagement.css';
import { App } from './App';
import { AppProvider } from './state/AppContext';
import { VerifyCertificate } from './pages/VerifyCertificate';

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter>
      <Routes>
        {/* Certificate checks are public so employers and clients can verify without an account. */}
        <Route path="verify" element={<VerifyCertificate />} />
        <Route path="verify/:code" element={<VerifyCertificate />} />
        <Route path="*" element={<AppProvider><App /></AppProvider>} />
      </Routes>
    </BrowserRouter>
  </React.StrictMode>,
);
