import { Outlet } from 'react-router-dom';
import Sidebar from './Sidebar';
import StatusBar from './StatusBar';
import useLibrary from '../lib/useLibrary';
import './Layout.css';

export default function Layout() {
  const library = useLibrary();
  return (
    <div className="app-shell">
      <Sidebar />
      <div className="app-main">
        <main className="app-content">
          <Outlet context={library} />
        </main>
        <StatusBar library={library} />
      </div>
    </div>
  );
}
