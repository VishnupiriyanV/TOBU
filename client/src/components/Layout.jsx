import { useEffect, useState } from 'react';
import { Outlet } from 'react-router-dom';
import Tour from './Tour';
import { tourSeen } from '../lib/tour';
import TopBar from './TopBar';
import useLibrary from '../lib/useLibrary';
import { RecordingProvider } from '../lib/recording';
import './Layout.css';

export default function Layout({ tourAllowed = true }) {
  const library = useLibrary();
  const ready = library.stats.ready;
  const [touring, setTouring] = useState(false);

  // First run: once onboarding is done and something is searchable, show the tour once
  const [autoTour, setAutoTour] = useState(false);
  if (!autoTour && tourAllowed && ready > 0 && !tourSeen()) {
    setAutoTour(true);
    setTouring(true);
  }
  useEffect(() => {
    const replay = () => setTouring(true);
    window.addEventListener('tobu:tour', replay);
    return () => window.removeEventListener('tobu:tour', replay);
  }, []);

  return (
    <RecordingProvider onSaved={library.refresh}>
      <div className="app-shell">
        <TopBar library={library} />
        <main className="app-content">
          <Outlet context={library} />
        </main>
        {touring && <Tour onClose={() => setTouring(false)} />}
      </div>
    </RecordingProvider>
  );
}
