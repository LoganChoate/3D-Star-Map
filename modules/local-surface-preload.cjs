const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('galaxySurfaces', {
    read: id => ipcRenderer.invoke('galaxy:read-reviewed-surface', id)
});
