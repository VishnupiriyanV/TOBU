// Whether the first-run tour has been seen, kept on this computer.
const KEY = 'tobu.tour';

export const tourSeen = () => {
  try { return localStorage.getItem(KEY) === 'done'; } catch { return true; }
};

export const finishTour = () => {
  try { localStorage.setItem(KEY, 'done'); } catch { /* private mode */ }
};

// Settings → "Show the tour again"
export const replayTour = () => {
  try { localStorage.removeItem(KEY); } catch { /* private mode */ }
  window.dispatchEvent(new Event('tobu:tour'));
};
