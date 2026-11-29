import * as THREE from '../vendor/three/build/three.module.js';
import { OrbitControls } from '../vendor/three/examples/jsm/controls/OrbitControls.js';
import { GLTFLoader } from '../vendor/three/examples/jsm/loaders/GLTFLoader.js';

const finitePositive = value => Number.isFinite(value) && value > 0;
const safeSource = url => { try { return new URL(url).protocol === 'https:'; } catch { return false; } };

// A portable asset must carry its own buffers and images. In particular, a
// successful local GLB fetch must not silently introduce a CDN dependency.
function inspectGlb(buffer, title) {
    const view = new DataView(buffer);
    if (view.byteLength < 20 || view.getUint32(0, true) !== 0x46546c67 || view.getUint32(4, true) !== 2 || view.getUint32(8, true) !== view.byteLength) throw new Error(`The ${title} asset is not a complete glTF 2 binary.`);
    const length = view.getUint32(12, true);
    if (view.getUint32(16, true) !== 0x4e4f534a || 20 + length > view.byteLength) throw new Error(`The ${title} asset has an invalid scene description.`);
    const description = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 20, length)));
    for (const resource of [...(description.buffers || []), ...(description.images || [])]) {
        if (resource.uri && !resource.uri.startsWith('data:')) throw new Error(`The ${title} asset requires an external image or buffer.`);
    }
    const supported = new Set(['KHR_materials_unlit', 'KHR_materials_emissive_strength', 'KHR_texture_transform']);
    if ((description.extensionsRequired || []).some(name => !supported.has(name))) throw new Error(`The ${title} asset requires an unsupported decoder or material extension.`);
    return description;
}

function releaseObject(root) {
    const geometries = new Set(), materials = new Set(), textures = new Set(), images = new Set();
    root?.traverse(object => {
        if (object.geometry) geometries.add(object.geometry);
        for (const material of Array.isArray(object.material) ? object.material : object.material ? [object.material] : []) {
            materials.add(material);
            for (const value of Object.values(material)) if (value?.isTexture) textures.add(value);
        }
    });
    for (const texture of textures) {
        if (texture.image?.close) images.add(texture.image);
        texture.dispose();
    }
    for (const material of materials) material.dispose();
    for (const geometry of geometries) geometry.dispose();
    for (const image of images) image.close();
    return { geometries:geometries.size, materials:materials.size, textures:textures.size, imageBitmaps:images.size };
}

/** Local glTF surface loading, controls, rendering and resource lifecycle. */
export class SurfaceAssetTrial {
    constructor({ mount = document.body, onOpen = () => {}, onClose = () => {}, embedded = false, controlsMount = null, onRequestClose = null } = {}, { key, title, bodyId = `solar:${key}` }) {
        Object.assign(this,{key,title,bodyId});
        this.manifestUrl = new URL(`../assets/${key}/manifest.json`,import.meta.url);
        this.modelUrl = new URL(`../assets/${key}/${key}.glb`,import.meta.url);
        this.mount = mount;
        this.onOpen = onOpen;
        this.onClose = onClose;
        this.embedded = embedded;
        this.controlsMount = controlsMount;
        this.onRequestClose = onRequestClose;
        this.suspended = false;
        this.isOpen = false;
        this.ready = Promise.resolve(false);
        this.status = 'closed';
        this.generation = 0;
        this.completedLoads = 0;
        this.discardedLoads = 0;
        this.lastRelease = null;
        this.lastDiscardedRelease = null;
        this.disposed = false;
    }

    open(body) {
        if (this.disposed) throw new Error(`The ${this.title} inspector has been disposed.`);
        if (body?.id !== this.bodyId) throw new Error(`This surface study is available for ${this.title}.`);
        if (this.isOpen) return this.ready;
        this.isOpen = true;
        this.status = 'loading';
        this.loadingStage = 'reading';
        this.body = body;
        this.generation++;
        this.abort = new AbortController();
        if (!this.embedded) {
            this.returnFocus = document.activeElement;
            this.inertElements = [...this.mount.children].map(element => [element,element.inert]);
            this.inertElements.forEach(([element]) => { element.inert = true; });
            this.previousOverflow = document.body.style.overflow;
            document.body.style.overflow = 'hidden';
        }
        this.buildShell();
        this.onOpen(body);
        const generation = this.generation;
        this.ready = this.load(generation, this.abort.signal);
        return this.ready;
    }

    buildShell() {
        this.element = document.createElement('section');
        const prefix = `${this.key}-trial`, title = this.title;
        this.element.id = prefix;
        this.element.className = `moon-trial${this.embedded ? ' inspection-embedded' : ''}`;
        if (!this.embedded) {
            this.element.setAttribute('role','dialog');
            this.element.setAttribute('aria-modal','true');
            this.element.setAttribute('aria-labelledby',`${prefix}-title`);
        }
        this.element.innerHTML = `
          <header class="moon-trial-header"><div><span class="moon-trial-eyebrow">SURFACE STUDY</span><h2 id="${prefix}-title">${title}</h2></div><button id="${prefix}-close">← Return to map</button></header>
          <div class="moon-trial-layout"><div id="${prefix}-stage" class="moon-trial-stage">
            <canvas id="${prefix}-canvas" tabindex="0" aria-label="Interactive ${title} surface. Drag to orbit, wheel or plus and minus to zoom, Home to reset, Escape to return to the map."></canvas>
            <div id="${prefix}-message" class="moon-trial-message" role="status" aria-live="polite">Loading the ${title} surface…</div>
            <div class="moon-trial-stage-footer"><p>Drag to orbit · Scroll to zoom · Home to reset</p><p id="${prefix}-motion-note">${this.motionNote}</p></div>
          </div><aside class="moon-trial-panel" aria-label="${title} appearance and inspection controls">
            <p class="moon-trial-lead">${this.lead}</p>
            <fieldset class="moon-trial-modes"><legend>Appearance</legend><button id="${prefix}-scientific" aria-pressed="true" disabled>Scientific</button><button id="${prefix}-artistic" aria-pressed="false" disabled>Artistic</button></fieldset>
            <p id="${prefix}-mode-note" class="moon-trial-note"></p>
            <div class="moon-trial-controls"><button id="${prefix}-home" disabled>Reset view</button><button id="${prefix}-turntable" aria-pressed="false" disabled>Turntable camera</button></div>
            <label for="${prefix}-light">Inspection light <output id="${prefix}-light-value">−30°</output></label><input id="${prefix}-light" type="range" min="-180" max="180" step="1" value="-30" disabled>
            <button id="${prefix}-sweep" aria-pressed="false" disabled>Sweep light</button>
            <dl id="${prefix}-facts"></dl>
            <p id="${prefix}-processing" class="moon-trial-note"></p>
            <details><summary>Source maps & appearance</summary><p class="moon-trial-note">${this.surfaceNote}</p><div id="${prefix}-sources"></div><p class="moon-trial-note">Surface appearance and inspection lighting are separate from the map’s retained historical body-center position.</p></details>
          </aside></div>`;
        this.mount.append(this.element);
        this.elements = Object.fromEntries([...this.element.querySelectorAll('[id]')].map(element => [element.id.slice(prefix.length+1),element]));
        if (this.embedded && this.controlsMount) {
            this.panel = this.element.querySelector('.moon-trial-panel');
            this.controlsMount.append(this.panel);
            const reference = document.createElement('details'), label = document.createElement('summary');
            label.textContent = 'Visual reference parameters';
            reference.append(label,this.elements.facts);
            this.panel.insertBefore(reference,this.elements.processing);
        }
        const options = {signal:this.abort.signal};
        this.elements.close.addEventListener('click', () => this.close(), options);
        this.elements.home.addEventListener('click', () => this.resetView(), options);
        this.elements.scientific.addEventListener('click', () => this.setMode('scientific'), options);
        this.elements.artistic.addEventListener('click', () => this.setMode('artistic'), options);
        this.elements.turntable.addEventListener('click', () => this.toggleTurntable(), options);
        this.elements.sweep.addEventListener('click', () => this.toggleSweep(), options);
        this.elements.light.addEventListener('input', event => {
            this.sweep = false;
            this.elements.sweep.setAttribute('aria-pressed','false');
            this.lightAzimuth = Number(event.target.value);
            this.updateLight();
        }, options);
        this.element.addEventListener('keydown', event => this.handleKey(event), options);
        if (!this.embedded) this.elements.close.focus({preventScroll:true});
    }

    get motionNote() { return 'Inspection lighting and camera motion demonstrate the terrain.'; }
    get lead() { return 'Explore the surface from any angle. Move the light to reveal the terrain.'; }
    get surfaceNote() { return ''; }
    get lightingFact() { return 'Adjustable inspection light'; }
    get openingMode() { return 'scientific'; }

    async readModel(signal) {
        const response = await fetch(this.modelUrl, {signal});
        if (!response.ok) throw new Error(`${this.title} geometry is unavailable (${response.status}).`);
        return response.arrayBuffer();
    }

    async decodeModel(buffer) {
        inspectGlb(buffer,this.title);
        const loader = new GLTFLoader();
        const gltf = await loader.parseAsync(buffer, new URL('.',this.modelUrl).href);
        return gltf.scene;
    }

    toggleTurntable() {
        this.controls.autoRotate = !this.controls.autoRotate;
        this.elements.turntable.setAttribute('aria-pressed',String(this.controls.autoRotate));
    }

    toggleSweep() {
        this.sweep = !this.sweep;
        this.elements.sweep.setAttribute('aria-pressed',String(this.sweep));
    }

    async load(generation, signal) {
        let loadedRoot = null;
        const current = () => this.isOpen && this.generation === generation && !signal.aborted;
        try {
            const response = await fetch(this.manifestUrl, {signal});
            if (!response.ok) throw new Error(`${this.title} source information is unavailable (${response.status}).`);
            const manifest = await response.json();
            if (manifest.schemaVersion !== 1 || manifest.body?.id !== this.body.id || !finitePositive(manifest.body.meanRadiusKm) || !finitePositive(manifest.geometry?.radiusUnits) || manifest.geometry.reliefScale !== 1 || !this.validManifest(manifest)) throw new Error(`${this.title} source information has incompatible identity, scale or relief units.`);
            if (!finitePositive(this.body.radiusKm) || Math.abs(manifest.body.meanRadiusKm - this.body.radiusKm) > 0.001) throw new Error(`The asset radius does not match the selected ${this.title} catalog record.`);
            if (!current()) return false;
            const buffer = await this.readModel(signal);
            if (!current()) return false;
            if (Number.isInteger(manifest.asset?.bytes) && manifest.asset.bytes !== buffer.byteLength) throw new Error(`${this.title} asset size does not match its source record.`);
            let actualHash = null;
            if (manifest.asset?.sha256) {
                actualHash = [...new Uint8Array(await crypto.subtle.digest('SHA-256',buffer))].map(value => value.toString(16).padStart(2,'0')).join('');
                if (actualHash !== manifest.asset.sha256.toLowerCase()) throw new Error(`${this.title} asset integrity check failed.`);
            }
            if (!current()) return false;
            this.loadingStage = 'decoding';
            this.elements.message.textContent = `Preparing the ${this.title} surface…`;
            loadedRoot = await this.decodeModel(buffer,manifest);
            if (!current()) {
                this.lastDiscardedRelease = releaseObject(loadedRoot);
                loadedRoot = null;
                this.discardedLoads++;
                return false;
            }
            this.manifest = manifest;
            this.assetInfo = {sha256:actualHash,bytes:buffer.byteLength};
            this.model = loadedRoot;
            loadedRoot = null;
            this.inspectModel();
            this.createScene();
            this.renderFacts();
            this.status = 'ready';
            this.loadingStage = null;
            this.completedLoads++;
            this.elements.message.hidden = true;
            Object.values(this.elements).filter(control => control.matches('button:disabled,input:disabled')).forEach(control => { control.disabled = false; });
            if (!this.embedded) this.elements.canvas.focus({preventScroll:true});
            this.previousFrameTime = performance.now();
            this.animate(this.previousFrameTime);
            return true;
        } catch (error) {
            if (loadedRoot) releaseObject(loadedRoot);
            if (!current()) return false;
            this.releaseScene();
            this.status = error.code === 'LOCAL_SURFACE_MISSING' ? 'unavailable' : 'error';
            this.loadingStage = null;
            const message = this.elements.message;
            message.hidden = false;
            const reason = error.message === 'Failed to fetch' ? 'The local surface files could not be read' : String(error.message || error).replace(/[.\s]+$/,'');
            message.textContent = `The ${this.title} surface could not be opened. ${reason}. Return to the map and try again.`;
            return false;
        }
    }

    validManifest() { return true; }

    inspectModel() {
        const root = this.model, vertex = new THREE.Vector3();
        root.updateMatrixWorld(true);
        let vertices = 0, triangles = 0, meshes = 0, minimumRadius = Infinity, maximumRadius = 0;
        const textures = new Map();
        root.traverse(object => {
            if (!object.isMesh) return;
            meshes++;
            const geometry = object.geometry, positions = geometry.getAttribute('position');
            if (!positions || !geometry.getAttribute('normal')) throw new Error(`${this.title} geometry lacks positions or surface normals.`);
            vertices += positions.count;
            triangles += (geometry.index?.count || positions.count) / 3;
            for (const material of Array.isArray(object.material) ? object.material : [object.material]) {
                for (const [role,texture] of [['color',material?.map],['normal',material?.normalMap]]) {
                    if (texture && !textures.has(texture)) textures.set(texture,{role,width:texture.image.width,height:texture.image.height,colorSpace:texture.colorSpace});
                }
            }
            for (let index=0; index<positions.count; index++) {
                vertex.fromBufferAttribute(positions,index).applyMatrix4(object.matrixWorld);
                const radius = vertex.length();
                if (!Number.isFinite(radius)) throw new Error(`${this.title} geometry contains invalid coordinates.`);
                minimumRadius = Math.min(minimumRadius,radius);
                maximumRadius = Math.max(maximumRadius,radius);
            }
        });
        const expectedRadius = this.manifest.geometry.radiusUnits;
        if (!meshes || minimumRadius < expectedRadius*0.9 || maximumRadius > expectedRadius*1.1) throw new Error(`The ${this.title} geometry is not centered at its documented physical scale.`);
        if (Number.isInteger(this.manifest.asset?.triangles) && triangles !== this.manifest.asset.triangles) throw new Error(`${this.title} triangle count does not match its export record.`);
        this.geometryInfo = {meshes,vertices,triangles,minimumRadius,maximumRadius,radiusUnits:expectedRadius};
        this.textureInfo = [...textures.values()];
        this.radius = maximumRadius;
    }

    createScene() {
        this.canvas = this.elements.canvas;
        this.scene = new THREE.Scene();
        this.scene.background = new THREE.Color('#05080d');
        this.scene.add(this.model);
        this.camera = this.createCamera();
        this.renderer = new THREE.WebGLRenderer({canvas:this.canvas,antialias:true,alpha:false});
        this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1,2));
        this.renderer.outputColorSpace = THREE.SRGBColorSpace;
        this.renderer.toneMapping = THREE.NoToneMapping;
        this.renderer.toneMappingExposure = 1;
        this.controls = new OrbitControls(this.camera,this.canvas);
        this.controls.enableDamping = true;
        this.controls.dampingFactor = 0.08;
        this.controls.enablePan = false;
        this.controls.minDistance = this.radius*1.08;
        this.controls.maxDistance = this.radius*18;
        this.controls.autoRotateSpeed = 0.7;
        this.keyLight = new THREE.DirectionalLight(0xffffff,3);
        this.scene.add(this.keyLight);
        this.fillLight = new THREE.AmbientLight(0xffffff,0.035);
        this.scene.add(this.fillLight);
        this.setMode(this.openingMode);
        this.lightAzimuth = -30;
        this.sweep = false;
        this.updateLight();
        this.resizeObserver = new ResizeObserver(() => this.resize());
        this.resizeObserver.observe(this.elements.stage);
        this.resize();
        this.resetView();
        this.frameCount = 0;
    }

    createCamera() { return new THREE.PerspectiveCamera(38,1,this.radius*0.005,this.radius*60); }

    renderFacts() {
        const manifest = this.manifest;
        const facts = [
            ['Catalog identity',manifest.body.id],
            ['Mean radius',`${new Intl.NumberFormat('en-US',{maximumFractionDigits:1}).format(manifest.body.meanRadiusKm)} km`],
            ['Relief','Physical height · 1× scale'],
            ['Lighting',this.lightingFact],
        ];
        const color = manifest.textures?.color;
        if (color?.width && color?.height) facts.push(['Displayed color map',`${color.width.toLocaleString()} × ${color.height.toLocaleString()} pixels`]);
        for (const [name,value] of facts) {
            const term = document.createElement('dt'), description = document.createElement('dd');
            term.textContent = name; description.textContent = value;
            this.elements.facts.append(term,description);
        }
        this.elements.processing.textContent = manifest.processingNote || 'Observation-derived NASA color and height maps. Color processing and polar fill are documented in the source information; this is not a raw measurement image.';
        for (const source of manifest.sources || []) {
            const block = document.createElement('p');
            if (safeSource(source.url)) {
                const anchor = document.createElement('a');
                anchor.href = source.url; anchor.textContent = source.label || 'NASA source';
                anchor.target = '_blank'; anchor.rel = 'noopener noreferrer'; block.append(anchor);
            }
            for (const value of [source.credit,source.processing].filter(Boolean)) {
                const note = document.createElement('span'); note.textContent = value; block.append(note);
            }
            this.elements.sources.append(block);
        }
    }

    resize() {
        if (!this.renderer || !this.element?.isConnected) return;
        const bounds = this.elements.stage.getBoundingClientRect();
        const width = Math.max(1,bounds.width), height = Math.max(1,bounds.height);
        this.camera.aspect = width/height;
        this.camera.updateProjectionMatrix();
        this.renderer.setSize(width,height,false);
    }

    resetView() {
        if (!this.controls) return;
        // Flush residual orbit damping before setting the exact home view.
        // Otherwise a reset during a drag/turntable continues to drift.
        this.controls.autoRotate = false;
        const damping = this.controls.enableDamping;
        this.controls.enableDamping = false;
        this.controls.update();
        const vertical = THREE.MathUtils.degToRad(this.camera.fov/2), horizontal = Math.atan(Math.tan(vertical)*this.camera.aspect);
        this.camera.position.set(0,0,this.radius/Math.sin(Math.min(vertical,horizontal))*1.12);
        this.controls.target.set(0,0,0);
        this.elements.turntable.setAttribute('aria-pressed','false');
        this.controls.update();
        this.controls.enableDamping = damping;
    }

    updateLight() {
        if (!this.keyLight) return;
        const azimuth = THREE.MathUtils.degToRad(this.lightAzimuth), elevation = THREE.MathUtils.degToRad(20);
        this.keyLight.position.set(Math.sin(azimuth)*Math.cos(elevation),Math.sin(elevation),Math.cos(azimuth)*Math.cos(elevation)).multiplyScalar(this.radius*8);
        this.elements.light.value = String(Math.round(this.lightAzimuth));
        this.elements['light-value'].value = `${Math.round(this.lightAzimuth)}°`;
    }

    setMode(mode) {
        if (!['scientific','artistic'].includes(mode) || !this.keyLight) return;
        this.mode = mode;
        const artistic = mode === 'artistic';
        // Presentation only: keep the approved mesh, relief, maps and radius intact.
        this.keyLight.color.set(artistic ? '#fff0d8' : '#ffffff');
        this.keyLight.intensity = artistic ? 3.5 : 3;
        this.fillLight.color.set(artistic ? '#aac9ff' : '#ffffff');
        this.fillLight.intensity = artistic ? 0.16 : 0.035;
        this.elements.scientific.setAttribute('aria-pressed',String(!artistic));
        this.elements.artistic.setAttribute('aria-pressed',String(artistic));
        this.elements['mode-note'].textContent = artistic
            ? 'Artistic lighting adds a warm key light and brighter blue fill. The NASA-derived surface, physical relief and catalog values are unchanged.'
            : 'Scientific presentation uses neutral inspection light and physical relief at 1× scale. The illumination is adjustable, not a prediction of the current lunar phase.';
        this.element.dataset.appearance = mode;
    }

    setSuspended(value) {
        this.suspended = !!value;
        cancelAnimationFrame(this.animationFrame);
        this.previousFrameTime = performance.now();
        if (!this.suspended && this.isOpen && this.status === 'ready') this.animate(this.previousFrameTime);
    }

    reduceMotion() {
        if (this.controls) {
            this.controls.autoRotate = false;
            this.controls.enableDamping = false;
            this.elements.turntable.setAttribute('aria-pressed','false');
        }
        this.sweep = false;
        if (this.elements) this.elements.sweep.setAttribute('aria-pressed','false');
    }

    animate(now) {
        if (!this.isOpen || this.status !== 'ready' || this.suspended) return;
        const delta = Math.min((now-this.previousFrameTime)/1000,0.1);
        this.previousFrameTime = now;
        this.advanceMotion(delta);
        this.controls.update(delta);
        this.renderer.render(this.scene,this.camera);
        this.frameCount++;
        this.animationFrame = requestAnimationFrame(time => this.animate(time));
    }

    advanceMotion(delta) {
        if (this.sweep) {
            this.lightAzimuth = ((this.lightAzimuth + delta*12 + 180)%360)-180;
            this.updateLight();
        }
    }

    handleKey(event) {
        if (!this.embedded && event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); this.close(); return; }
        if (!this.embedded && event.key === 'Tab') {
            const focusable = [...this.element.querySelectorAll('button:not(:disabled),input:not(:disabled),summary,a[href],canvas')].filter(element => element.getClientRects().length);
            const first = focusable[0], last = focusable.at(-1);
            if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
            else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
            return;
        }
        if (event.target !== this.canvas || !this.controls) return;
        if (event.key === 'Home') { event.preventDefault(); this.resetView(); }
        else if (['+','=','-','_'].includes(event.key)) {
            event.preventDefault();
            const factor = ['+','='].includes(event.key) ? 0.85 : 1/0.85;
            this.zoomBy(factor);
        }
    }

    zoomBy(factor) {
        const offset = this.camera.position.clone().sub(this.controls.target);
        offset.setLength(THREE.MathUtils.clamp(offset.length()*factor,this.controls.minDistance,this.controls.maxDistance));
        this.camera.position.copy(this.controls.target).add(offset);
        this.controls.update();
    }

    snapshot() {
        return {
            status:this.status, isOpen:this.isOpen, objectId:this.isOpen ? this.body?.id : null,
            mode:this.mode || null, suspended:this.suspended,
            loadingStage:this.loadingStage || null,
            completedLoads:this.completedLoads, discardedLoads:this.discardedLoads,
            geometry:this.geometryInfo ? {...this.geometryInfo} : null,
            asset:this.assetInfo ? {...this.assetInfo} : null,
            textures:this.textureInfo?.map(texture => ({...texture})) || [],
            frameCount:this.frameCount || 0,
            camera:this.camera?.position.toArray() || null,
            lightAzimuth:this.lightAzimuth ?? null,
            turntable:!!this.controls?.autoRotate, sweep:!!this.sweep,
            renderer:this.renderer ? {textures:this.renderer.info.memory.textures,geometries:this.renderer.info.memory.geometries,drawCalls:this.renderer.info.render.calls,triangles:this.renderer.info.render.triangles,maxTextureSize:this.renderer.capabilities.maxTextureSize} : null,
            lastRelease:this.lastRelease,
            lastDiscardedRelease:this.lastDiscardedRelease,
        };
    }

    releaseScene() {
        cancelAnimationFrame(this.animationFrame);
        this.resizeObserver?.disconnect();
        this.controls?.dispose();
        if (this.model) this.lastRelease = releaseObject(this.model);
        if (this.renderer) {
            this.renderer.renderLists.dispose();
            this.renderer.dispose();
            this.renderer.forceContextLoss();
        }
        this.scene?.clear();
        this.model = this.scene = this.camera = this.controls = this.keyLight = this.fillLight = this.renderer = this.canvas = this.resizeObserver = null;
        this.manifest = null;
        this.geometryInfo = null;
        this.assetInfo = null;
        this.textureInfo = null;
        this.sweep = false;
    }

    close({fromHost = false} = {}) {
        if (!this.isOpen) return;
        if (this.embedded && !fromHost && this.onRequestClose) { this.onRequestClose(); return; }
        this.isOpen = false;
        this.generation++;
        this.abort.abort();
        this.releaseScene();
        this.element.remove();
        this.panel?.remove();
        this.panel = null;
        this.element = this.elements = null;
        this.inertElements?.forEach(([element,previous]) => { element.inert = previous; });
        this.inertElements = [];
        if (!this.embedded) document.body.style.overflow = this.previousOverflow;
        this.status = 'closed';
        this.loadingStage = null;
        this.onClose(this.body);
        if (this.returnFocus?.isConnected) this.returnFocus.focus({preventScroll:true});
        this.returnFocus = null;
    }

    dispose() {
        this.close({fromHost:true});
        this.disposed = true;
    }
}
