import * as THREE from '../vendor/three/build/three.module.js';
import { SurfaceAssetTrial } from './SurfaceAssetTrial.js';

const asset = file => new URL(`../assets/venus/${file}`, import.meta.url);
const axis = new THREE.Vector3(0,1,0);
const views = {
    surface: {label:'Magellan Surface', note:'Radar backscatter with true-scale elevation. Both measurements cover 95.1% of Venus.',
        key:[['radar','Radar missing'],['elevation','Elevation missing'],['both','Radar and elevation missing'],['site','Venera landing sites']]},
    clouds: {label:'Akatsuki Clouds', note:'June 16, 2016 at 09:17 UTC · 365 nm ultraviolet in false color · 28.2% usable coverage.',
        key:[['cloud','Screened out or unobserved']]},
    'venera-13': {label:'Venera 13 Landing Site'},
    'venera-14': {label:'Venera 14 Landing Site'},
};
const vector = value => Array.isArray(value) && value.length===3 && value.every(Number.isFinite);

function addGapLegend(stage, keys) {
    const legend = document.createElement('ul');
    legend.className = 'venus-gap-key';
    legend.setAttribute('aria-label','Coverage legend');
    for (const [color,label] of keys) {
        const item = document.createElement('li');
        const swatch = document.createElement('span');
        swatch.className = `venus-swatch venus-${color}`;
        item.append(swatch,label);
        legend.append(item);
    }
    stage.append(legend);
}

function landingMarker(site) {
    const longitude = THREE.MathUtils.degToRad(site.east), latitude = THREE.MathUtils.degToRad(site.north);
    const point = new THREE.Vector3(Math.cos(latitude)*Math.cos(longitude),Math.sin(latitude),
        -Math.cos(latitude)*Math.sin(longitude));
    const marker = new THREE.Mesh(new THREE.RingGeometry(.011,.019,36),
        new THREE.MeshBasicMaterial({color:'#ffb36a'}));
    marker.position.copy(point).multiplyScalar(1.00275);
    marker.quaternion.setFromUnitVectors(new THREE.Vector3(0,0,1),point);
    return marker;
}

class VenusGlobe extends SurfaceAssetTrial {
    constructor(options, view, sites) {
        super(options,{key:'venus',title:views[view].label});
        this.view = view;
        this.sites = sites;
        this.manifestUrl = asset(`${view}.json`);
        this.modelUrl = asset(`${view}.glb`);
    }

    get lead() { return views[this.view].note; }
    get motionNote() { return '24-second inspection turntable'; }
    get surfaceNote() {
        return this.view==='surface'
            ? 'The radar image shows backscatter. Relief uses the 6,051 km mapping datum. The catalog retains its separately defined mean radius.'
            : 'Mapped on the nominal 70 km cloud shell. The turntable shows the same dated observation throughout.';
    }
    get lightingFact() { return this.view==='surface' ? 'Soft inspection light' : 'False-color ultraviolet radiance'; }

    validManifest({view,motion,coverageFraction,textures}) {
        return view===this.view && vector(motion?.openingDirection) && motion.periodSeconds===24
            && (view==='clouds' || vector(motion.lightDirection))
            && coverageFraction>0 && coverageFraction<1 && textures?.color?.width>0;
    }

    buildShell() {
        super.buildShell();
        this.panel.querySelector('.moon-trial-modes').hidden = true;
        this.elements.light.hidden = true;
        this.elements.light.labels[0].hidden = true;
        this.elements.sweep.hidden = true;
        this.elements['mode-note'].hidden = true;
        this.elements.turntable.textContent = 'Play turntable';
        addGapLegend(this.elements.stage,views[this.view].key);
    }

    createCamera() { return new THREE.OrthographicCamera(-1,1,1,-1,.001,24); }

    createScene() {
        this.model.traverse(object => {
            if (!object.isMesh) return;
            const material = object.material;
            if (this.view==='surface') {
                material.emissive.set(0xffffff);
                material.emissiveMap = material.map;
                material.emissiveIntensity = .72;
            } else {
                object.material = new THREE.MeshBasicMaterial({map:material.map});
                material.dispose();
            }
        });
        if (this.view==='surface') {
            for (const site of this.sites) this.model.add(landingMarker(site));
        }
        super.createScene();
        this.keyLight.intensity = 1.2;
        this.fillLight.intensity = .08;
        this.controls.minZoom = .5;
        this.controls.maxZoom = 7;
        this.controls.addEventListener('start',() => this.setPlaying(false));
    }

    setMode() {
        this.mode = 'scientific';
        this.element.dataset.appearance = 'scientific';
    }

    renderFacts() {
        super.renderFacts();
        if (this.view==='clouds') {
            for (const term of this.elements.facts.querySelectorAll('dt')) {
                if (term.textContent==='Relief') {
                    term.textContent = 'Cloud shell';
                    term.nextElementSibling.textContent = '70 km nominal altitude';
                }
            }
        }
    }

    resize() {
        if (!this.renderer || !this.element?.isConnected) return;
        const bounds = this.elements.stage.getBoundingClientRect();
        const width = Math.max(1,bounds.width), height = Math.max(1,bounds.height);
        const aspect = width/height;
        const vertical = 1.23 * this.radius * Math.max(1,1/aspect);
        Object.assign(this.camera,{left:-vertical*aspect,right:vertical*aspect,top:vertical,bottom:-vertical});
        this.camera.updateProjectionMatrix();
        this.renderer.setSize(width,height,false);
    }

    resetView() {
        if (!this.controls) return;
        this.setPlaying(false);
        // Clear residual drag motion before restoring the approved opening direction.
        this.controls.enableDamping = false;
        this.controls.update();
        this.camera.position.fromArray(this.manifest.motion.openingDirection).multiplyScalar(4);
        this.controls.target.set(0,0,0);
        this.camera.zoom = 1;
        this.camera.updateProjectionMatrix();
        this.controls.update();
        this.controls.enableDamping = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        this.updateLight();
    }

    updateLight() {
        if (this.manifest.motion.lightDirection) this.keyLight.position.fromArray(this.manifest.motion.lightDirection).multiplyScalar(8);
    }

    setPlaying(value) {
        this.playing = value;
        this.elements.turntable.setAttribute('aria-pressed',String(value));
        this.elements.turntable.textContent = value ? 'Pause turntable' : 'Play turntable';
    }

    toggleTurntable() { this.setPlaying(!this.playing); }
    reduceMotion() { if (this.controls) { this.setPlaying(false); this.controls.enableDamping = false; } }

    advanceMotion(delta) {
        if (!this.playing) return;
        const angle = Math.PI*2*delta/this.manifest.motion.periodSeconds;
        this.camera.position.applyAxisAngle(axis,angle);
        this.keyLight.position.applyAxisAngle(axis,angle);
    }

    handleKey(event) {
        if (event.target===this.canvas && event.code==='Space' && this.controls) {
            event.preventDefault();
            if (!event.repeat) this.toggleTurntable();
        } else super.handleKey(event);
    }

    zoomBy(factor) {
        this.setPlaying(false);
        this.camera.zoom = THREE.MathUtils.clamp(this.camera.zoom/factor,this.controls.minZoom,this.controls.maxZoom);
        this.camera.updateProjectionMatrix();
    }

    snapshot() {
        return {...super.snapshot(),turntable:!!this.playing,
            coverage:this.manifest?.coverageFraction,periodSeconds:this.manifest?.motion.periodSeconds};
    }
}

export class VenusAssetTrial {
    constructor(options) { this.options = options; }

    open(body) {
        this.body = body;
        const abort = this.abort = new AbortController();
        const panel = this.panel = document.createElement('section');
        panel.className = 'venus-view-controls';
        const label = document.createElement('label');
        label.htmlFor = 'venus-view';
        label.textContent = 'Venus view';
        this.selector = document.createElement('select');
        this.selector.id = label.htmlFor;
        for (const [id,view] of Object.entries(views)) this.selector.add(new Option(view.label,id));
        this.message = document.createElement('p');
        this.message.setAttribute('role','status');
        this.back = document.createElement('button');
        this.back.textContent = 'Back to Magellan Surface';
        this.retry = document.createElement('button');
        this.retry.textContent = 'Retry selected view';
        panel.append(label,this.selector,this.back,this.message,this.retry);
        this.controlsMount.append(panel);
        this.selector.addEventListener('change',() => this.selectView(this.selector.value),{signal:abort.signal});
        this.back.addEventListener('click',() => {
            this.selector.focus({preventScroll:true});
            this.selectView('surface');
        },{signal:abort.signal});
        this.retry.addEventListener('click',() => this.selectView(this.selector.value),{signal:abort.signal});
        this.sites = fetch(asset('landing-sites.json'),{signal:abort.signal})
            .then(response => {
                if (!response.ok) throw new Error('Landing-site information could not be loaded.');
                return response.json();
            }).catch(() => []);
        return this.selectView('surface');
    }

    selectView(view) {
        if (!this.abort || !Object.hasOwn(views,view)) return Promise.resolve(false);
        this.clearView();
        const request = this.request = {view,status:'loading'};
        this.selector.value = view;
        this.back.hidden = view==='surface';
        this.retry.hidden = true;
        this.message.textContent = `Opening ${views[view].label}…`;
        this.ready = this.loadView(request).then(ready => {
            if (request!==this.request) return false;
            request.status = ready ? 'ready' : request.status==='unavailable' ? 'unavailable' : 'error';
            this.message.textContent = ready ? '' : request.status==='unavailable'
                ? 'The verified panorama is unavailable in the local image library.' : `${views[view].label} could not be opened.`;
            this.retry.hidden = ready;
            return ready;
        });
        return this.ready;
    }

    async loadView(request) {
        const sites = await this.sites;
        if (request!==this.request) return false;
        if (views[request.view].key) {
            const globe = this.globe = new VenusGlobe(
                {...this.options,mount:this.mount,controlsMount:this.controlsMount},request.view,sites);
            globe.setSuspended(this.suspended);
            return globe.open(this.body);
        }
        const site = sites.find(record => record.id===`venus:${request.view}`);
        if (!site) return false;
        return this.loadPanorama(site,request);
    }

    async loadPanorama(site,request) {
        const view = this.panorama = document.createElement('article');
        view.className = 'venus-panorama';
        const heading = document.createElement('h2');
        heading.textContent = views[request.view].label;
        const layout = document.createElement('div');
        layout.className = 'venus-landing-layout';
        const figure = document.createElement('figure');
        const caption = document.createElement('figcaption');
        caption.textContent = `${site.scan} · ${site.date}`;
        figure.append(caption);
        const locator = document.createElement('figure');
        const map = new Image(320,320);
        map.src = asset(site.locator).href;
        map.alt = `Radar globe with the approximate Venera ${site.number} landing site marked in amber`;
        const coordinates = document.createElement('figcaption');
        coordinates.textContent = `Approximate site · ${Math.abs(site.north)}° S, ${site.east}° E`;
        locator.append(map,coordinates);
        const source = document.createElement('a');
        source.href = site.archiveUrl;
        source.target = '_blank';
        source.rel = 'noopener noreferrer';
        source.textContent = 'Soviet Venera program · NASA image archive';
        layout.append(figure,locator);
        view.append(heading,layout,source);
        this.mount.append(view);
        try {
            const photo = await window.galaxySurfaces?.read(site.id);
            if (request!==this.request) return false;
            if (photo?.status!=='available') {
                request.status = 'unavailable';
                caption.textContent = 'Local panorama unavailable. The landing-site locator and archived source link are available.';
                return false;
            }
            const image = new Image(...site.dimensions);
            image.alt = site.number===13
                ? 'Venera 13 color panorama of the rocky Venus surface and nearby lander hardware'
                : 'Two Venera 14 black-and-white panoramas of flat fractured rock and lander hardware';
            this.photoUrl = URL.createObjectURL(new Blob([photo.bytes],{type:'image/png'}));
            image.src = this.photoUrl;
            await image.decode();
            if (request!==this.request) return false;
            figure.prepend(image);
            request.photoSize = [image.naturalWidth,image.naturalHeight];
            return true;
        } catch {
            if (request===this.request) caption.textContent = 'The local panorama could not be opened.';
            return false;
        }
    }

    get status() { return this.request?.status || 'closed'; }
    setSuspended(value) { this.suspended = value; this.globe?.setSuspended(value); }
    reduceMotion() { this.globe?.reduceMotion(); }
    handleKey(event) { this.globe?.handleKey(event); }
    snapshot() {
        return {...this.globe?.snapshot(),view:this.request?.view ?? null,status:this.status,
            photoSize:this.request?.photoSize ?? null,lastRelease:this.lastRelease};
    }

    clearView() {
        this.request = null;
        if (this.globe) {
            this.globe.dispose();
            this.lastRelease = this.globe.lastRelease || this.lastRelease;
            this.globe = null;
        }
        this.panorama?.remove();
        this.panorama = null;
        if (this.photoUrl) URL.revokeObjectURL(this.photoUrl);
        this.photoUrl = null;
    }

    close() {
        this.abort?.abort();
        this.abort = null;
        this.clearView();
        this.panel?.remove();
        this.panel = null;
    }
    dispose() { this.close(); }
}
