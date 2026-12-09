import { NavLink } from 'react-router-dom';
import './Sidebar.css';

const NAV = [
  { to: '/', icon: 'search', label: 'Search' },
  { to: '/library', icon: 'school', label: 'Library' },
];

export default function Sidebar() {
  return (
    <aside className="sidebar">
      <img src="./logo.svg" alt="TOBU" className="sidebar-logo" />
      <nav className="sidebar-nav">
        {NAV.map(({ to, icon, label }) => (
          <NavLink
            key={to}
            to={to}
            end={to === '/'}
            className={({ isActive }) => `sidebar-item ${isActive ? 'sidebar-item--active' : ''}`}
          >
            <span className="material-symbols-outlined">{icon}</span>
            <span className="sidebar-label">{label}</span>
          </NavLink>
        ))}
      </nav>
    </aside>
  );
}
