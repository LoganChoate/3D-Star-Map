import * as THREE from '../vendor/three/build/three.module.js';
import { SurfaceAssetTrial } from './SurfaceAssetTrial.js';

const views = {
    globe: {label:'Mercury Globe'},
    rim: {label:'Caloris Rim and Ailey',bounds:[171,179,40,48]},
    interior: {label:'Eastern Basin Interior',bounds:[167,175,28,36]},
};
const modes = ['scientific','artistic'];
const regions = Object.entries(views).filter(([,view]) => view.bounds);
const locatorRadius = 1 + 7/2439.4;
const clickTolerance = 5; // CSS pixels
const vector = value => Array.isArray(value) && value.length===3 && value.every(Number.isFinite);
const validFrame = frame => vector(frame?.camera) && vector(frame.up) && vector(frame.sun);

function outline([west,east,south,north]) {
    const points = [];
    for (const [a,b] of [[[west,north],[east,north]],[[east,north],[east,south]],
        [[east,south],[west,south]],[[west,south],[west,north]]]) {
        for (let index=0; index<24; index++) {
            const fraction = index/24;
            const lon = THREE.MathUtils.degToRad(THREE.MathUtils.lerp(a[0],b[0],fraction));
            const lat = THREE.MathUtils.degToRad(THREE.MathUtils.lerp(a[1],b[1],fraction));
            points.push(new THREE.Vector3(Math.cos(lat)*Math.cos(lon),Math.sin(lat),-Math.cos(lat)*Math.sin(lon))
                .multiplyScalar(locatorRadius));
        }
    }
    return new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(points),
        new THREE.LineBasicMaterial({color:'#80e7cf'}));
}

class MercurySurface extends SurfaceAssetTrial {
    constructor(options, view, onRegion, fromGlobe) {
        super(options,{key:'mercury',title:views[view].label});
        this.view = view;
        this.onRegion = onRegion;
        this.fromGlobe = fromGlobe;
        this.manifestUrl = new URL(`../assets/mercury/${view}.json`,import.meta.url);
        this.modelUrl = new URL(`../assets/mercury/${view}.glb`,import.meta.url);
        this.nextVector = new THREE.Vector3();
    }

    get motionNote() {
        return this.view==='globe' ? 'Click either teal outline to visit Caloris · 24-second orbit' : '8-second orbit or light sweep · Relief at 1× scale';
    }
    get lead() { return 'Play the photographed view or sweep light over the measured terrain.'; }
    get surfaceNote() {
        return 'MESSENGER recorded near-infrared brightness. The grayscale photographs contain recorded shadows; the light sweep uses neutral terrain.';
    }
    get lightingFact() { return 'Illustrative inspection lighting'; }

    validManifest(manifest) {
        const {motion,asset} = manifest;
        return manifest.view === this.view && vector(motion?.target)
            && [motion.orthographicWidth,motion.periodSeconds].every(value => Number.isFinite(value) && value>0)
            && modes.every(mode => Array.isArray(motion[mode]) && motion[mode].length>=2 && motion[mode].every(validFrame))
            && /^[a-f0-9]{64}$/.test(asset?.sha256)
            && [asset.bytes,asset.triangles].every(value => Number.isInteger(value) && value>0);
    }

    buildShell() {
        super.buildShell();
        if (this.fromGlobe) this.element.classList.add('mercury-region-arrival');
        if (this.view==='globe') this.elements.canvas.setAttribute('aria-label',
            'Interactive Mercury globe. Click either outlined area to visit Caloris. Use Mercury view to choose a region by keyboard. Drag to orbit, scroll to zoom, or press Home to reset.');
        this.elements.light.hidden = true;
        this.elements.light.labels[0].hidden = true;
    }

    createCamera() { return new THREE.OrthographicCamera(-1,1,1,-1,.001,25); }

    createScene() {
        // Keep the reviewed materials so Scientific can restore the photographic surface.
        const photoMeshes = [];
        this.model.traverse(mesh => { if (mesh.isMesh) photoMeshes.push([mesh,mesh.material]); });
        this.photoMeshes = photoMeshes;
        this.clay = new THREE.MeshStandardMaterial({color:new THREE.Color().setScalar(.33),roughness:1});
        if (this.view==='globe') {
            this.markers = new THREE.Group();
            for (const [key,region] of regions) {
                const marker = outline(region.bounds);
                marker.name = key;
                this.markers.add(marker);
            }
            this.model.add(this.markers);
        }
        super.createScene();
        this.controls.minDistance = .02;
        this.controls.maxDistance = 18;
        this.controls.minZoom = .5;
        this.controls.maxZoom = 8;
        this.controls.addEventListener('start',() => this.setPlaying(false));
        if (this.view==='globe') this.bindRegionPicking();
        this.resetView();
    }

    bindRegionPicking() {
        const canvas = this.canvas;
        const options = {signal:this.abort.signal};
        const raycaster = new THREE.Raycaster();
        const locator = new THREE.Sphere(new THREE.Vector3(),locatorRadius);
        const hit = new THREE.Vector3();
        let gesture = null;
        const pick = event => {
            if (!this.markers?.visible || this.status!=='ready') return null;
            const bounds = canvas.getBoundingClientRect();
            const x = (event.clientX-bounds.left)/bounds.width;
            const y = (event.clientY-bounds.top)/bounds.height;
            if (x<0 || x>1 || y<0 || y>1) return null;
            this.camera.updateMatrixWorld();
            raycaster.setFromCamera({x:2*x-1,y:1-2*y},this.camera);
            // The closest intersection uses the same radius as the outlines
            // and prevents selecting a region on the far side of the globe.
            if (!raycaster.ray.intersectSphere(locator,hit)) return null;
            const east = (THREE.MathUtils.radToDeg(Math.atan2(-hit.z,hit.x))+360)%360;
            const north = THREE.MathUtils.radToDeg(Math.asin(THREE.MathUtils.clamp(hit.y/locatorRadius,-1,1)));
            return regions.find(([,region]) => {
                const [west,eastBound,south,northBound] = region.bounds;
                return east>=west && east<=eastBound && north>=south && north<=northBound;
            })?.[0] ?? null;
        };
        const hover = key => {
            canvas.style.cursor = key ? 'pointer' : '';
            for (const marker of this.markers.children) {
                marker.material.color.set(marker.name===key ? '#dcfff3' : '#80e7cf');
            }
        };
        const moved = event => Math.hypot(event.clientX-gesture.x,event.clientY-gesture.y)>clickTolerance;
        canvas.addEventListener('pointerdown',event => {
            if (gesture || event.button!==0 || !event.isPrimary) {
                gesture = null;
                return;
            }
            const region = pick(event);
            gesture = {pointer:event.pointerId,x:event.clientX,y:event.clientY,region,moved:false};
        },options);
        canvas.addEventListener('pointermove',event => {
            if (gesture && event.pointerId===gesture.pointer) gesture.moved ||= moved(event);
            hover(!event.buttons && event.pointerType!=='touch' ? pick(event) : null);
        },options);
        canvas.addEventListener('pointerup',event => {
            const key = gesture?.pointer===event.pointerId && !gesture.moved && !moved(event) ? gesture.region : null;
            gesture = null;
            if (key && key===pick(event)) {
                // Let OrbitControls finish its pointerup before releasing the globe.
                queueMicrotask(() => { if (this.isOpen) this.onRegion(key); });
            }
        },{...options,capture:true});
        canvas.addEventListener('pointerleave',() => hover(null),options);
        for (const type of ['pointercancel','lostpointercapture','wheel']) {
            canvas.addEventListener(type,() => { gesture = null; hover(null); },options);
        }
        this.clearRegionHover = () => hover(null);
    }

    resize() {
        if (!this.renderer || !this.element?.isConnected) return;
        const {width,height} = this.elements.stage.getBoundingClientRect();
        const aspect = Math.max(1,width)/Math.max(1,height);
        const halfHeight = this.manifest.motion.orthographicWidth * .375 * Math.max(1,4/(3*aspect));
        const halfWidth = halfHeight*aspect;
        Object.assign(this.camera,{left:-halfWidth,right:halfWidth,top:halfHeight,bottom:-halfHeight});
        this.camera.updateProjectionMatrix();
        this.renderer.setSize(Math.max(1,width),Math.max(1,height),false);
    }

    setMode(mode) {
        if (!modes.includes(mode) || !this.keyLight) return;
        this.mode = mode;
        const photo = mode==='scientific';
        for (const [mesh,material] of this.photoMeshes) mesh.material = photo ? material : this.clay;
        if (this.markers) this.markers.visible = photo;
        this.clearRegionHover?.();
        this.keyLight.intensity = photo ? (this.view==='globe' ? 2.05 : 1.35) : 2.3;
        this.fillLight.intensity = .055;
        this.elements.scientific.setAttribute('aria-pressed',String(photo));
        this.elements.artistic.setAttribute('aria-pressed',String(!photo));
        this.elements.turntable.hidden = !photo;
        this.elements.sweep.hidden = photo;
        this.elements['mode-note'].textContent = photo
            ? 'Measured grayscale photographs with fixed inspection lighting.'
            : 'Neutral-gray terrain with an illustrative moving light. The camera holds its review pose.';
        this.element.dataset.appearance = mode;
        this.resetView();
    }

    resetView() {
        if (!this.controls) return;
        this.setPlaying(false);
        this.elapsed = 0;
        this.controls.enableDamping = false;
        this.controls.update();
        this.controls.target.fromArray(this.manifest.motion.target);
        this.camera.zoom = 1;
        this.camera.updateProjectionMatrix();
        this.applyPose();
        this.controls.update();
    }

    updateLight() { if (this.controls && this.mode) this.applyPose(); }

    applyPose() {
        const {periodSeconds} = this.manifest.motion;
        const track = this.manifest.motion[this.mode];
        const index = this.elapsed/periodSeconds*(track.length-1);
        const left = Math.floor(index), right = Math.min(left+1,track.length-1);
        const mix = (target,field) => target.fromArray(track[left][field])
            .lerp(this.nextVector.fromArray(track[right][field]),index-left);
        mix(this.camera.position,'camera');
        mix(this.camera.up,'up').normalize();
        mix(this.keyLight.position,'sun').normalize().multiplyScalar(8);
    }

    advanceMotion(delta) {
        if (!this.playing) return;
        this.elapsed = (this.elapsed+Math.max(0,delta))%this.manifest.motion.periodSeconds;
        this.applyPose();
    }

    setPlaying(value) {
        this.playing = value;
        const photo = this.mode==='scientific';
        this.elements.turntable.setAttribute('aria-pressed',String(value&&photo));
        this.elements.sweep.setAttribute('aria-pressed',String(value&&!photo));
        this.elements.turntable.textContent = value&&photo ? 'Pause orbit' : 'Play orbit';
        this.elements.sweep.textContent = value&&!photo ? 'Pause light sweep' : 'Play light sweep';
        if (value) this.camera.zoom = 1;
        this.camera?.updateProjectionMatrix();
    }

    toggleTurntable() { if (this.mode==='scientific') this.setPlaying(!this.playing); }
    toggleSweep() { if (this.mode==='artistic') this.setPlaying(!this.playing); }
    reduceMotion() { if (this.controls) this.setPlaying(false); }

    zoomBy(factor) {
        this.setPlaying(false);
        this.camera.zoom = THREE.MathUtils.clamp(this.camera.zoom/factor,this.controls.minZoom,this.controls.maxZoom);
        this.camera.updateProjectionMatrix();
    }

    snapshot() {
        return {...super.snapshot(),turntable:!!this.playing&&this.mode==='scientific',
            sweep:!!this.playing&&this.mode==='artistic',elapsedSeconds:this.elapsed ?? null,
            lightDirection:this.keyLight?.position.clone().normalize().toArray() ?? null,
            periodSeconds:this.manifest?.motion.periodSeconds ?? null,locatorWindows:this.markers?.children.length ?? 0};
    }

    releaseScene() {
        for (const [mesh,material] of this.photoMeshes || []) mesh.material = material;
        this.clay?.dispose();
        super.releaseScene();
        this.clay = this.markers = this.photoMeshes = null;
        this.clearRegionHover = null;
        this.elapsed = null;
        this.playing = false;
    }
}

/** Own the region selector while keeping just one local surface and renderer resident. */
export class MercuryAssetTrial {
    constructor(options) { this.options = options; }

    open(body) {
        this.body = body;
        const scope = this.abort = new AbortController();
        const panel = this.panel = document.createElement('section');
        panel.className = 'mercury-view-controls';
        const label = document.createElement('label');
        label.htmlFor = 'mercury-region';
        label.textContent = 'Mercury view';
        this.selector = document.createElement('select');
        this.selector.id = label.htmlFor;
        for (const [value,view] of Object.entries(views)) this.selector.add(new Option(view.label,value));
        this.viewStatus = document.createElement('p');
        this.viewStatus.setAttribute('role','status');
        this.back = document.createElement('button');
        this.back.textContent = 'Back to Mercury globe';
        this.back.hidden = true;
        this.retry = document.createElement('button');
        this.retry.textContent = 'Retry selected view';
        this.retry.hidden = true;
        panel.append(label,this.selector,this.back,this.viewStatus,this.retry);
        this.controlsMount.append(panel);
        this.selector.addEventListener('change',() => this.selectView(this.selector.value),{signal:scope.signal});
        this.back.addEventListener('click',() => {
            this.selector.focus({preventScroll:true});
            this.selectView('globe');
        },{signal:scope.signal});
        this.retry.addEventListener('click',() => this.selectView(this.selector.value),{signal:scope.signal});
        return this.selectView('globe');
    }

    selectView(view, fromGlobe = false) {
        if (!this.abort || !Object.hasOwn(views,view)) return Promise.resolve(false);
        if (this.surface) {
            this.surface.dispose();
            this.lastRelease = this.surface.lastRelease || this.lastRelease;
        }
        const active = this.surface = new MercurySurface(
            {...this.options,mount:this.mount,controlsMount:this.controlsMount},view,
            region => this.selectView(region,true),fromGlobe);
        active.setSuspended(this.suspended);
        this.selector.value = view;
        this.back.hidden = view==='globe';
        this.retry.hidden = true;
        this.viewStatus.textContent = `Loading ${views[view].label}…`;
        this.ready = active.open(this.body).then(result => {
            if (this.surface!==active) return false;
            this.viewStatus.textContent = result ? '' : `${views[view].label} could not be opened.`;
            this.retry.hidden = result;
            if (result && fromGlobe) active.canvas.focus({preventScroll:true});
            return result;
        });
        return this.ready;
    }

    get status() { return this.surface?.status || 'closed'; }
    setSuspended(value) { this.suspended = value; this.surface?.setSuspended(value); }
    reduceMotion() { this.surface?.reduceMotion(); }
    snapshot() { return {...this.surface?.snapshot(),view:this.surface?.view ?? null,lastRelease:this.lastRelease}; }

    close() {
        this.abort?.abort();
        this.abort = null;
        if (this.surface) {
            this.surface.dispose();
            this.lastRelease = this.surface.lastRelease || this.lastRelease;
        }
        this.surface = null;
        this.panel?.remove();
        this.panel = null;
    }
    dispose() { this.close(); }
}
