import { Link } from 'react-router-dom';
import { stageLabel } from '../lib/format';
import './StatusBar.css';

// One line that answers "is my stuff searchable yet?"
export default function StatusBar({ library }) {
  const { stats, offline, folders } = library;

  let text;
  let tone = '';
  if (offline) {
    tone = 'error';
    text = 'Engine not running';
  } else if (!folders) {
    text = 'Connecting…';
  } else if (stats.pending.length) {
    const r = stats.running;
    text = r
      ? `${stageLabel(r.stage)} ${r.file_name}`
      : `${stats.pending.length} file${stats.pending.length > 1 ? 's' : ''} waiting`;
  } else if (stats.total === 0) {
    text = 'Library is empty';
  } else {
    text = `${stats.ready} file${stats.ready === 1 ? '' : 's'} searchable`;
  }

  return (
    <div className={`status ${tone ? `status--${tone}` : ''}`} role="status">
      <span className="status-text">{text}</span>
      {stats.running && !offline && (
        <span className="status-progress" aria-label={`${Math.round((stats.running.progress || 0) * 100)} percent`}>
          <span className="tail-track status-track"><span className="tail" style={{ width: `${Math.max(4, (stats.running.progress || 0) * 100)}%` }} /></span>
          <span className="num">{Math.round((stats.running.progress || 0) * 100)}%</span>
        </span>
      )}
      {stats.pending.length > 1 && !offline && stats.running && (
        <span className="status-more num">+{stats.pending.length - 1}</span>
      )}
      {stats.failed > 0 && !offline && <Link to="/library" className="status-failed">{stats.failed} failed</Link>}
      {stats.missing > 0 && !offline && (
        <Link to="/library" className="status-failed" title="Moved or deleted since they were added">
          {stats.missing} moved or deleted
        </Link>
      )}
    </div>
  );
}
