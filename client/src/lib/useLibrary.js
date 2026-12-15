import { useCallback, useEffect, useRef, useState } from 'react';
import { getLibrary } from '../api';

// Polls the library: every 2 s while indexing or disconnected, every 5 s otherwise.
// Also refreshes at once when any request loses the backend or the window regains focus.
export default function useLibrary() {
  const [folders, setFolders] = useState(null);
  const [offline, setOffline] = useState(false);
  const busyRef = useRef(false);
  const offlineRef = useRef(false);

  const refresh = useCallback(async () => {
    try {
      const data = await getLibrary();
      const list = data.folders || [];
      busyRef.current = list.some((f) => f.files.some((x) => x.state === 'queued' || x.state === 'running'));
      setFolders(list);
      offlineRef.current = false;
      setOffline(false);
    } catch {
      offlineRef.current = true;
      setOffline(true);
    }
  }, []);

  useEffect(() => {
    let timer;
    let alive = true;
    let inFlight = false;
    const loop = async () => {
      if (inFlight) return;
      inFlight = true;
      await refresh();
      inFlight = false;
      if (alive) timer = setTimeout(loop, busyRef.current || offlineRef.current ? 2000 : 5000);
    };
    // Skip when a poll is already running or we already know we're offline:
    // a failing poll fires connection-lost itself, and must not re-trigger.
    const now = (e) => {
      if (inFlight || (e?.type === 'tobu:connection-lost' && offlineRef.current)) return;
      clearTimeout(timer);
      loop();
    };
    loop();
    window.addEventListener('tobu:connection-lost', now);
    window.addEventListener('focus', now);
    return () => {
      alive = false;
      clearTimeout(timer);
      window.removeEventListener('tobu:connection-lost', now);
      window.removeEventListener('focus', now);
    };
  }, [refresh]);

  const files = (folders || []).flatMap((f) => f.files);
  const stats = {
    total: files.length,
    ready: files.filter((f) => f.state === 'indexed').length,
    pending: files.filter((f) => f.state === 'queued' || f.state === 'running'),
    failed: files.filter((f) => f.state === 'failed').length,
    missing: files.filter((f) => f.state === 'missing').length,
    running: files.find((f) => f.state === 'running') || null,
  };

  return { folders, stats, offline, refresh };
}
