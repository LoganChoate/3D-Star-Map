// Audit the exact Windows candidate before installing its desktop moon integration.
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const asar = require('@electron/asar');

const root = path.join(__dirname, '..');
const [releasePath, reportPath] = process.argv.slice(2);
if (!releasePath || !reportPath) throw new Error('Usage: node scripts/check_martian_moon_package.cjs RELEASE_DIR REPORT.json');
const release = path.resolve(releasePath);
const unpacked = path.join(release, 'win-unpacked');
const archive = path.join(unpacked, 'resources', 'app.asar');
const version = require('../package.json').version;
const installer = path.join(release, `3D Star Map Explorer Setup ${version}.exe`);
const hash = bytes => crypto.createHash('sha256').update(bytes).digest('hex');
const descriptors = ['phobos', 'deimos'].map(name => require(`../data/martian-moons/${name}.json`));
const surfaceHashes = new Set(descriptors.map(data => data.asset.sha256));
const surfaceSizes = new Set(descriptors.map(data => data.asset.bytes));
const prohibited = /(?:\.(?:surface|blend\d*|obj)|(?:_spc_|[-_]v1-review)[^/\\]*\.(?:zip|csv))$/i;
const sourceFiles = new Set();

for (const raw of asar.listPackage(archive)) {
    const file = raw.replace(/^[\\/]+/, '').replaceAll('\\', '/');
    const archivePath = path.normalize(file);
    const stat = asar.statFile(archive, archivePath);
    if (stat.files) continue;
    assert.ok(!prohibited.test(file), `Unexpected model file in app.asar: ${file}`);
    if (surfaceSizes.has(stat.size)) {
        assert.ok(!surfaceHashes.has(hash(asar.extractFile(archive, archivePath))), 'A local-only surface was packaged');
    }
    if (file.startsWith('node_modules/') || file === 'package.json') continue;
    assert.equal(hash(asar.extractFile(archive, archivePath)), hash(fs.readFileSync(path.join(root, file))), file);
    sourceFiles.add(file);
}
function inspectLooseFiles(directory) {
    for (const entry of fs.readdirSync(directory, {withFileTypes: true})) {
        const file = path.join(directory, entry.name);
        if (entry.isDirectory()) inspectLooseFiles(file);
        else {
            assert.ok(!prohibited.test(file), `Unexpected loose surface file: ${entry.name}`);
            if (surfaceSizes.has(fs.statSync(file).size)) {
                assert.ok(!surfaceHashes.has(hash(fs.readFileSync(file))), 'A local-only surface was copied beside the app');
            }
        }
    }
}
inspectLooseFiles(unpacked);
const required = ['main.js', 'script.js', 'modules/local-surface-preload.cjs', 'modules/LocalSurfaceLibrary.cjs',
    'modules/MartianMoonAssetTrial.js', 'data/martian-moons.json', 'data/martian-moons/phobos.json',
    'data/martian-moons/deimos.json', 'tests/martian-moon-inspection-runtime.js'];
for (const file of required) assert.ok(sourceFiles.has(file), `Missing ${file}`);
assert.equal(JSON.parse(asar.extractFile(archive, 'package.json')).version, version);
const report = {status:'passed',version,archiveSha256:hash(fs.readFileSync(archive)),
    installerSha256:hash(fs.readFileSync(installer)),matchingProjectFiles:sourceFiles.size,
    requiredFiles:required,localOnlySurfacesInPackage:0};
fs.writeFileSync(reportPath, JSON.stringify(report, null, 2) + '\n');
console.log(JSON.stringify(report));
