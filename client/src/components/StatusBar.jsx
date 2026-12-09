import { stageLabel } from '../lib/format';
import './StatusBar.css';

// One line that answers "is my stuff searchable yet?"
export default function StatusBar({ library }) {
  const { stats, offline, folders } = library;

  let dot = 'ok';
  let text;
  if (offline) {
    dot = 'err';
    text = "Can't reach the TOBU engine. Is the backend running?";
  } else if (!folders) {
    dot = 'idle';
    text = 'Connecting…';
  } else if (stats.pending.length) {
    dot = 'busy';
    const r = stats.running;
    text = `Indexing ${stats.pending.length} file${stats.pending.length > 1 ? 's' : ''}`;
    if (r) text += ` · ${stageLabel(r.stage)} ${r.file_name} (${Math.round(r.progress || 0)}%)`;
  } else if (stats.total === 0) {
    dot = 'idle';
    text = 'Library is empty';
  } else {
    text = `${stats.ready} file${stats.ready === 1 ? '' : 's'} ready to search`;
  }

  return (
    <footer className="statusbar">
      <span className={`statusbar-dot statusbar-dot--${dot}`} />
      <span className="statusbar-text">{text}</span>
      {stats.failed > 0 && !offline && (
        <span className="statusbar-failed">{stats.failed} failed</span>
      )}
      <span className="statusbar-right">Private · runs on this computer</span>
    </footer>
  );
}
