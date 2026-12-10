import { NavLink } from 'react-router-dom';
import StatusBar from './StatusBar';
import './TopBar.css';

const NAV = [
  { to: '/', label: 'Search' },
  { to: '/library', label: 'Library' },
];

export default function TopBar({ library }) {
  return (
    <header className="topbar">
      <NavLink to="/" className="topbar-mark" aria-label="TOBU, search">
        <img src="./logo.svg" alt="" width="24" height="24" />
        TOBU
      </NavLink>
      <nav className="topbar-nav" aria-label="Main">
        {NAV.map(({ to, label }) => (
          <NavLink
            key={to}
            to={to}
            end={to === '/'}
            className={({ isActive }) => `topbar-link ${isActive ? 'topbar-link--active' : ''}`}
          >
            {label}
          </NavLink>
        ))}
      </nav>
      <StatusBar library={library} />
    </header>
  );
}
