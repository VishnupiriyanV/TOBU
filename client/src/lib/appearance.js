// How TOBU looks: theme, accent colour, text size and reading font. Kept on this computer
// (localStorage). index.html applies the saved choice before the first paint, so a dark
// theme never flashes white; this module changes it live and follows the system theme.
const KEY = 'tobu.appearance';

export const DEFAULTS = { theme: 'system', accent: 'rust', text: 'm', reading: 'sans' };

export const OPTIONS = {
  theme: [['system', 'Match this computer'], ['light', 'Light'], ['dark', 'Dark']],
  accent: [['rust', 'Rust'], ['bamboo', 'Bamboo'], ['berry', 'Berry'], ['snow', 'Snow']],
  text: [['s', 'Small'], ['m', 'Medium'], ['l', 'Large']],
  reading: [['sans', 'Sans-serif'], ['serif', 'Serif']],
};

export function loadAppearance() {
  try {
    const a = { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) || '{}') };
    if (!OPTIONS.accent.some(([v]) => v === a.accent)) a.accent = DEFAULTS.accent;
    return a;
  } catch {
    return { ...DEFAULTS };
  }
}

const dark = () => window.matchMedia?.('(prefers-color-scheme: dark)').matches;

export function applyAppearance(a) {
  const el = document.documentElement;
  const theme = a.theme === 'system' ? (dark() ? 'dark' : 'light') : a.theme;
  el.dataset.theme = theme;
  el.dataset.accent = a.accent;
  el.dataset.text = a.text;
  el.dataset.reading = a.reading;
  // The desktop app: match the window frame, native dialogs and the start-up page
  window.electron?.setTheme?.(a.theme);
}

export function saveAppearance(a) {
  try { localStorage.setItem(KEY, JSON.stringify(a)); } catch { /* private mode: still applies */ }
  applyAppearance(a);
}

// "Match this computer" follows the system switching between light and dark
export function followSystemTheme() {
  const mq = window.matchMedia?.('(prefers-color-scheme: dark)');
  if (!mq) return () => {};
  const on = () => { const a = loadAppearance(); if (a.theme === 'system') applyAppearance(a); };
  mq.addEventListener('change', on);
  return () => mq.removeEventListener('change', on);
}
