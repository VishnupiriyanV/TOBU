import { Outlet } from 'react-router-dom';
import TopBar from './TopBar';
import useLibrary from '../lib/useLibrary';
import { RecordingProvider } from '../lib/recording';
import './Layout.css';

export default function Layout() {
  const library = useLibrary();
  return (
    <RecordingProvider onSaved={library.refresh}>
      <div className="app-shell">
        <TopBar library={library} />
        <main className="app-content">
          <Outlet context={library} />
        </main>
      </div>
    </RecordingProvider>
  );
}
