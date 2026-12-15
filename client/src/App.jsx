import { Component, useEffect, useState } from 'react';
import { HashRouter, Routes, Route } from 'react-router-dom';
import Layout from './components/Layout';
import SearchPage from './pages/SearchPage';
import LibraryPage from './pages/LibraryPage';
import SettingsPage from './pages/SettingsPage';
import Onboarding from './components/Onboarding';
import { API_BASE } from './api';
import { applyAppearance, followSystemTheme, loadAppearance } from './lib/appearance';

class ErrorBoundary extends Component {
  state = { error: null };
  static getDerivedStateFromError(error) { return { error }; }
  render() {
    if (this.state.error) {
      return (
        <div className="empty" style={{ height: '100%' }}>
          
          <h2>Something went wrong</h2>
          <p>{this.state.error.message}</p>
          <button type="button" className="btn" onClick={() => this.setState({ error: null })}>Try again</button>
        </div>
      );
    }
    return this.props.children;
  }
}

export default function App() {
  const [onboarding, setOnboarding] = useState(null); // null = still checking

  useEffect(() => {
    applyAppearance(loadAppearance());
    return followSystemTheme();
  }, []);

  useEffect(() => {
    fetch(`${API_BASE}/system/onboarding-status`)
      .then((r) => r.json())
      .then((d) => setOnboarding(d.ok ? !d.data.completed : false))
      .catch(() => setOnboarding(false)); // backend down: the app shows that itself
  }, []);

  if (onboarding === null) return null;

  return (
    <HashRouter>
      {onboarding && <Onboarding onComplete={() => setOnboarding(false)} />}
      <ErrorBoundary>
        <Routes>
          <Route element={<Layout tourAllowed={!onboarding} />}>
            <Route path="/" element={<SearchPage />} />
            <Route path="/library" element={<LibraryPage />} />
            <Route path="/settings" element={<SettingsPage />} />
          </Route>
        </Routes>
      </ErrorBoundary>
    </HashRouter>
  );
}
