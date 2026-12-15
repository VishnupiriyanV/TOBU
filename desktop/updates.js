// Updates from GitHub releases (package.json: build.publish).
//
// Windows and Linux (AppImage): a new version downloads in the background and installs
// when TOBU closes; the student can also restart into it right away.
// macOS: an unsigned app cannot replace itself, so TOBU only says a new version is out
// and opens its download page.
const { app, dialog, shell } = require('electron');

const RELEASES = 'https://github.com/VishnupiriyanV/TOBU/releases/latest';
const FIRST_CHECK_MS = 15 * 1000;        // after start-up, so the engine starts first
const RECHECK_MS = 6 * 60 * 60 * 1000;   // TOBU often stays open for a whole day

function canInstallItself() {
  if (process.platform === 'win32') return true;
  if (process.platform === 'linux') return Boolean(process.env.APPIMAGE); // not a .deb or a dev run
  return false;
}

function startUpdates({ getWindow, beforeInstall }) {
  if (!app.isPackaged) return;
  let autoUpdater;
  try {
    ({ autoUpdater } = require('electron-updater'));
  } catch (e) {
    console.error('Updates disabled:', e.message);
    return;
  }
  const installs = canInstallItself();
  autoUpdater.autoDownload = installs;
  autoUpdater.autoInstallOnAppQuit = installs;
  autoUpdater.logger = console;
  let told = null; // the version the student was already told about

  autoUpdater.on('error', (e) => console.error('Update check failed:', e && e.message)); // offline: try later

  autoUpdater.on('update-available', async (info) => {
    if (installs || told === info.version) return;
    told = info.version;
    const { response } = await dialog.showMessageBox(getWindow(), {
      type: 'info',
      message: `TOBU ${info.version} is out`,
      detail: 'Download it from the release page and install it over this version. Your library stays.',
      buttons: ['Open download page', 'Later'],
      defaultId: 0,
      cancelId: 1,
    });
    if (response === 0) shell.openExternal(RELEASES);
  });

  autoUpdater.on('update-downloaded', async (info) => {
    if (told === info.version) return;
    told = info.version;
    const { response } = await dialog.showMessageBox(getWindow(), {
      type: 'info',
      message: `TOBU ${info.version} is ready`,
      detail: 'It installs when you close TOBU. Your library and settings stay.',
      buttons: ['Restart now', 'When I close TOBU'],
      defaultId: 1,
      cancelId: 1,
    });
    if (response === 0) {
      beforeInstall();
      autoUpdater.quitAndInstall();
    }
  });

  const check = () => autoUpdater.checkForUpdates().catch((e) => console.error('Update check failed:', e && e.message));
  setTimeout(check, FIRST_CHECK_MS);
  setInterval(check, RECHECK_MS);
}

module.exports = { startUpdates, canInstallItself };
