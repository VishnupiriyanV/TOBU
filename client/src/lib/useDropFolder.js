import { useState } from 'react';

// Drop a folder (or file) from the file manager onto an element.
// Only the desktop app can read where a dropped item lives on disk.
export function droppedPath(e) {
  const file = e.dataTransfer?.files?.[0];
  if (!file) return '';
  if (window.electron?.pathForFile) return window.electron.pathForFile(file) || '';
  return file.path || '';
}

export default function useDropFolder(onPath) {
  const [over, setOver] = useState(false);
  return {
    'data-over': over || undefined,
    onDragOver: (e) => { e.preventDefault(); setOver(true); },
    onDragLeave: () => setOver(false),
    onDrop: (e) => {
      e.preventDefault();
      setOver(false);
      const p = droppedPath(e);
      if (p) onPath(p);
    },
  };
}
