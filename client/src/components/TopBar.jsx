import { useEffect, useState } from 'react';
import { NavLink } from 'react-router-dom';
import { getLastSearch, onLastSearch } from '../lib/lastSearch';
import StatusBar from './StatusBar';
import './TopBar.css';

const NAV = [
  { to: '/', label: 'Search' },
  { to: '/library', label: 'Library' },
  { to: '/settings', label: 'Settings' },
];

export default function TopBar({ library }) {
  const [lastSearch, setLast] = useState(getLastSearch());
  useEffect(() => onLastSearch(setLast), []);
  const href = (to) => (to === '/' && lastSearch ? `/?${lastSearch}` : to);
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
            to={href(to)}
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
