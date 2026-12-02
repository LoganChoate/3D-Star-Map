const path = require('node:path');
const { open } = require('node:fs/promises');
const { createHash } = require('node:crypto');

const records = new Map([
    ['moon:mars:i', {file:'phobos.surface', asset:require('../data/martian-moons/phobos.json').asset}],
    ['moon:mars:ii', {file:'deimos.surface', asset:require('../data/martian-moons/deimos.json').asset}],
    ...require('../assets/venus/landing-sites.json').map(record => [record.id,record])
]);

function libraryDirectory(app) {
    const base = process.platform === 'win32'
        ? process.env.LOCALAPPDATA || path.join(app.getPath('home'), 'AppData', 'Local')
        : process.platform === 'darwin' ? app.getPath('appData')
        : process.env.XDG_DATA_HOME || path.join(app.getPath('home'), '.local', 'share');
    return path.join(base, 'Galaxy Map', 'surface-library', 'v1');
}

async function readSurface(directory, id) {
    const record = records.get(id);
    if (!record) return {status:'invalid'};
    let file;
    try {
        file = await open(path.join(directory, record.file), 'r');
        const stat = await file.stat();
        if (!stat.isFile() || stat.size !== record.asset.bytes) return {status:'invalid'};
        const bytes = Buffer.allocUnsafe(record.asset.bytes);
        let offset = 0;
        while (offset < bytes.length) {
            const {bytesRead} = await file.read(bytes, offset, bytes.length - offset, offset);
            if (!bytesRead) return {status:'invalid'};
            offset += bytesRead;
        }
        if (createHash('sha256').update(bytes).digest('hex') !== record.asset.sha256) return {status:'invalid'};
        return {status:'available', bytes:new Uint8Array(bytes.buffer,bytes.byteOffset,bytes.byteLength)};
    } catch (error) {
        return {status:error.code === 'ENOENT' || error.code === 'ENOTDIR' ? 'unavailable' : 'invalid'};
    } finally {
        await file?.close();
    }
}

module.exports = {libraryDirectory,readSurface};
