const { app, BrowserWindow, dialog, ipcMain, shell } = require('electron');
const path = require('path');
const { spawn, spawnSync } = require('child_process');
const { startUpdates } = require('./updates');
const http = require('http');

// Determine if we are running in development or production mode
const isDev = process.env.NODE_ENV === 'development' || !app.isPackaged;
let mainWindow;
let backendProcess;

function getBackendConfig() {
  if (isDev) {
    // Dev mode: Spawn python directly from virtual environment in the project root
    const pythonExecutable = process.platform === 'win32'
      ? path.join(__dirname, '..', '.venv', 'Scripts', 'python.exe')
      : path.join(__dirname, '..', '.venv', 'bin', 'python');
    
    const scriptPath = path.join(__dirname, '..', 'tobu_launcher.py');
    return { 
      command: pythonExecutable, 
      args: [scriptPath],
      cwd: path.join(__dirname, '..')
    };
  } else {
    // Prod mode: Spawn the PyInstaller bundled executable
    const binaryName = process.platform === 'win32' ? 'fastapi-server.exe' : 'fastapi-server';
    // Use process.resourcesPath/dist/fastapi-server/...
    const binaryPath = path.join(process.resourcesPath, 'dist', 'fastapi-server', binaryName);
    return { 
      command: binaryPath, 
      args: [],
      cwd: process.resourcesPath
    };
  }
}

function startBackend() {
  return new Promise((resolve, reject) => {
    const { command, args, cwd } = getBackendConfig();
    console.log('=== BACKEND CONFIG ===');
    console.log('Command:', command);
    console.log('Args:', args);
    console.log('CWD:', cwd);
    console.log('__dirname:', __dirname);
    console.log('======================');
    console.log(`Starting backend: ${command} ${args.join(' ')}`);
    
    // Spawn the backend process
    backendProcess = spawn(command, args, { cwd, stdio: 'inherit' });

    // Health check polling settings
    let isReady = false;
    let failed = false;
    let attempts = 0;
    // A first start after installing can be slow (antivirus scans every engine file).
    const maxAttempts = 360; // 360 attempts * 500ms = 3 minutes

    const fail = (err) => {
      if (isReady || failed) return;
      failed = true;
      reject(err);
    };

    backendProcess.on('error', (err) => {
      console.error('Failed to start backend process:', err);
      fail(err);
    });

    // An engine that exits at once may have found one already serving (left over from
    // a crash): the next health check decides.
    let exitCode;
    backendProcess.on('exit', (code) => { exitCode = code; });

    const checkHealth = () => {
      if (failed) return;
      attempts++;
      const req = http.get('http://127.0.0.1:8000/api/v1/health', (res) => {
        res.resume();
        if (res.statusCode === 200) {
          isReady = true;
          resolve();
        } else {
          retryOrFail();
        }
      });

      req.on('error', () => {
        retryOrFail();
      });

      req.end();
    };

    const retryOrFail = () => {
      if (isReady || failed) return;
      if (exitCode !== undefined) {
        fail(new Error(`The engine stopped while starting (exit code ${exitCode}).`));
      } else if (attempts >= maxAttempts) {
        fail(new Error('The engine did not answer within 3 minutes.'));
      } else {
        setTimeout(checkHealth, 500);
      }
    };

    // Start initial health check
    setTimeout(checkHealth, 500);
  });
}

let backendReady = false;

// The window opens at once with a "Starting TOBU" page, so a double-click always shows
// something; the app itself loads once the engine answers.
function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1200,
    height: 800,
    icon: path.join(__dirname, '..', 'build', 'icon.ico'),
    autoHideMenuBar: true,
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      preload: path.join(__dirname, 'preload.js'),
    },
  });

  if (backendReady) loadApp();
  else mainWindow.loadFile(path.join(__dirname, 'starting.html'));

  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

function loadApp() {
  if (!mainWindow) return;
  if (isDev) {
    // Development: Load Vite dev server
    mainWindow.loadURL('http://localhost:5173');
    mainWindow.webContents.openDevTools();
  } else {
    // Production: Load the built React app
    mainWindow.loadFile(path.join(__dirname, '..', 'client', 'dist', 'index.html'));
  }
}

// Native pickers: they open in front of the window on every platform,
// unlike the backend's tkinter dialog.
const MEDIA_FILTER = {
  name: 'Lectures, slides and notes',
  extensions: ['mp4', 'mkv', 'mov', 'webm', 'avi', 'm4v', 'mp3', 'm4a', 'wav', 'ogg', 'opus', 'flac', 'aac', 'pdf', 'md', 'txt'],
};

ipcMain.handle('dialog:pick-folder', async () => {
  const result = await dialog.showOpenDialog(mainWindow, { title: 'Choose a course folder', properties: ['openDirectory'] });
  return result.canceled ? '' : result.filePaths[0];
});

ipcMain.handle('dialog:pick-files', async () => {
  const result = await dialog.showOpenDialog(mainWindow, { title: 'Add files', properties: ['openFile', 'multiSelections'], filters: [MEDIA_FILTER] });
  return result.canceled ? [] : result.filePaths;
});

ipcMain.handle('shell:open-external', async (_event, url) => {
  // Only web links (a lecture's original page); never local paths or other schemes.
  if (typeof url === 'string' && /^https?:\/\//i.test(url)) await shell.openExternal(url);
});

// One TOBU at a time: a second launch (an impatient double-click) brings the first forward.
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (!mainWindow) return;
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.focus();
  });
}

let updatesStarted = false;

async function boot() {
  try {
    await startBackend();
    backendReady = true;
    loadApp();
    if (!updatesStarted) {
      updatesStarted = true;
      startUpdates({ getWindow: () => mainWindow, beforeInstall: stopBackend });
    }
  } catch (error) {
    stopBackend();
    const { response } = await dialog.showMessageBox(mainWindow, {
      type: 'error',
      title: 'TOBU could not start',
      message: 'TOBU’s search engine did not start.',
      detail: `${error.message}\n\nTry again. If it keeps happening, restart the computer, then reinstall TOBU if that does not help. Your library is kept either way.`,
      buttons: ['Try again', 'Quit'],
      defaultId: 0,
      cancelId: 1,
    });
    if (response === 0) return boot();
    app.quit();
  }
}

app.whenReady().then(() => {
  if (!gotLock) return;
  createWindow();
  boot();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createWindow();
    }
  });
});

// Stops the engine. On Windows this waits until it has exited: an update's installer
// replaces the engine's files right after TOBU quits, and Windows locks a running file.
function stopBackend() {
  if (backendProcess && !backendProcess.killed && backendProcess.exitCode === null) {
    console.log('Terminating backend process...');
    if (process.platform === 'win32') {
      // taskkill /t ends the whole process tree, so no uvicorn worker is left behind
      spawnSync('taskkill', ['/pid', String(backendProcess.pid), '/f', '/t']);
    } else {
      backendProcess.kill('SIGTERM');
    }
  }
}

app.on('will-quit', stopBackend);

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});
