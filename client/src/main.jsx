// Polyfill for Chromium < 126 (Electron 30)
if (typeof URL !== 'undefined' && !URL.parse) {
  URL.parse = (url, base) => {
    try { return new URL(url, base); } catch { return null; }
  };
}

import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/hanken-grotesk/wght.css'
import '@fontsource-variable/newsreader/opsz.css'
import '@fontsource/ibm-plex-mono/400.css'
import '@fontsource/ibm-plex-mono/500.css'
import 'material-symbols/outlined.css'
import './index.css'
import App from './App.jsx'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
