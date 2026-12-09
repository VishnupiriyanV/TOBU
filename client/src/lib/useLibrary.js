import { useCallback, useEffect, useRef, useState } from 'react';
import { getLibrary } from '../api';

// Polls the library. Fast while something is indexing, slow otherwise.
export default function useLibrary() {
  const [folders, setFolders] = useState(null);
  const [offline, setOffline] = useState(false);
  const busyRef = useRef(false);

  const refresh = useCallback(async () => {
    try {
      const data = await getLibrary();
      const list = data.folders || [];
      busyRef.current = list.some((f) => f.files.some((x) => x.state === 'queued' || x.state === 'running'));
      setFolders(list);
      setOffline(false);
    } catch {
      setOffline(true);
    }
  }, []);

  useEffect(() => {
    let timer;
    let alive = true;
    const loop = async () => {
      await refresh();
      if (alive) timer = setTimeout(loop, busyRef.current ? 2000 : 10000);
    };
    loop();
    return () => { alive = false; clearTimeout(timer); };
  }, [refresh]);

  const files = (folders || []).flatMap((f) => f.files);
  const stats = {
    total: files.length,
    ready: files.filter((f) => f.state === 'indexed').length,
    pending: files.filter((f) => f.state === 'queued' || f.state === 'running'),
    failed: files.filter((f) => f.state === 'failed').length,
    running: files.find((f) => f.state === 'running') || null,
  };

  return { folders, stats, offline, refresh };
}
