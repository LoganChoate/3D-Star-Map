const { app, BrowserWindow, ipcMain, session } = require('electron');
const path = require('path');
const fs = require('fs');
const { pathToFileURL } = require('node:url');
const { libraryDirectory, readSurface } = require('./modules/LocalSurfaceLibrary.cjs');
const entryUrl = pathToFileURL(path.join(__dirname, 'index.html')).href;

const verificationArg = process.argv.find(arg => arg.startsWith('--verify-offline='));
const verificationDirectory = verificationArg ? path.resolve(verificationArg.slice('--verify-offline='.length)) : null;
const offline = process.argv.includes('--offline') || !!verificationDirectory;
if (verificationDirectory) {
  fs.mkdirSync(path.join(verificationDirectory, 'profile'), { recursive: true });
  app.setPath('userData', path.join(verificationDirectory, 'profile'));
}

// The dashboard's custom URL is launch-only. Its contents are never evaluated,
// opened as files or forwarded to the renderer. Keep repeat launches in one window.
let mainWindow = null;
const hasInstanceLock = !!verificationDirectory || app.requestSingleInstanceLock();
function focusMainWindow() {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.show();
  mainWindow.focus();
}

if (!hasInstanceLock) {
  app.quit();
} else {
  app.on('second-instance', focusMainWindow);
  app.on('open-url', event => {
    event.preventDefault();
    focusMainWindow();
  });
}

function checkForUpdates() {
  // Updating is optional; a missing network or update service must never prevent exploration.
  if (!app.isPackaged || offline) return;
  try {
    const { autoUpdater } = require('electron-updater');
    autoUpdater.autoDownload = false;
    autoUpdater.on('error', error => console.warn('Update check unavailable:', error.message));
    Promise.resolve(autoUpdater.checkForUpdates()).catch(error => {
      console.warn('Continuing without updates:', error.message);
    });
  } catch (error) {
    console.warn('Optional updater unavailable:', error.message);
  }
}

function createWindow() {
  // Create the browser window.
  mainWindow = new BrowserWindow({
    width: 1600,
    height: 900,
    // icon: path.join(__dirname, 'build/galaxy_map_icon.ico'), // Optional: set window icon when asset is available
    webPreferences: {
      contextIsolation: true,
      preload: path.join(__dirname, 'modules', 'local-surface-preload.cjs'),
    }
  });

  // and load the index.html of the app.
  mainWindow.loadFile(path.join(__dirname, 'index.html'));
  mainWindow.on('closed', () => { mainWindow = null; });

  // Optional: Open the DevTools.
  // mainWindow.webContents.openDevTools();
}

if (hasInstanceLock) app.whenReady().then(() => {
  ipcMain.handle('galaxy:read-reviewed-surface', (event, id) => {
    if (event.sender !== mainWindow?.webContents || !event.senderFrame
        || event.senderFrame !== event.sender.mainFrame || event.senderFrame.url.split('#')[0] !== entryUrl)
      return {status:'invalid'};
    return readSurface(libraryDirectory(app), id);
  });
  if (offline) {
    session.defaultSession.enableNetworkEmulation({ offline: true });
    if (verificationDirectory) {
      require('./tests/offline-runtime.cjs').attach(app, session.defaultSession, verificationDirectory);
    } else {
      session.defaultSession.webRequest.onBeforeRequest(
        { urls: ['http://*/*', 'https://*/*', 'ws://*/*', 'wss://*/*'] },
        (_details, callback) => callback({ cancel: true })
      );
    }
  }
  createWindow();
  checkForUpdates();
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});
