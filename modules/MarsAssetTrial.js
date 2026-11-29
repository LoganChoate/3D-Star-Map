import * as THREE from '../vendor/three/build/three.module.js';
import { SurfaceAssetTrial } from './SurfaceAssetTrial.js';

const north = new THREE.Vector3(0,1,0);
const vector = value => Array.isArray(value) && value.length === 3 && value.every(Number.isFinite);

export class MarsAssetTrial extends SurfaceAssetTrial {
    constructor(options, definition = {key:'mars',title:'Mars'}) {
        super(options,definition);
    }

    get motionPose() { return this.manifest.motion[this.mode]; }

    get motionNote() { return 'Eight-second inspection motions. The map and this close-up use retained historical data.'; }
    get lead() { return 'Orbit manually or play the camera turntable in Scientific mode and the light sweep in Artistic mode.'; }
    get surfaceNote() { return 'USGS Viking supplies the grayscale surface. MOLA supplies the physical shape and relief. Unobserved pixels use a neutral fill.'; }
    get lightingFact() { return 'Historical sunlight or illustrative survey light'; }

    buildShell() {
        super.buildShell();
        this.elements.light.hidden = true;
        this.elements.light.labels[0].hidden = true;
    }

    validManifest(manifest) {
        const motion = manifest.motion;
        return Number.isFinite(motion?.periodSeconds) && motion.periodSeconds > 0
            && Number.isFinite(motion.orthographicSpan) && motion.orthographicSpan > 2
            && /^\d+(\.\d+)?$/.test(motion.historicalEpochTdbJd)
            && ['scientific','artistic'].every(mode => vector(motion[mode]?.camera) && vector(motion[mode]?.sun))
            && /^([a-f0-9]{64})$/.test(manifest.asset?.sha256)
            && Number.isInteger(manifest.asset.bytes) && manifest.asset.bytes > 0
            && Number.isInteger(manifest.asset.triangles) && manifest.asset.triangles > 0;
    }

    createCamera() {
        return new THREE.OrthographicCamera(-1,1,1,-1,.01,16);
    }

    createScene() {
        super.createScene();
        this.controls.minZoom = 0.45;
        this.controls.maxZoom = 8;
        this.controls.addEventListener('start', () => this.setPlaying(false));
    }

    resize() {
        if (!this.renderer || !this.element?.isConnected) return;
        const bounds = this.elements.stage.getBoundingClientRect();
        const width = Math.max(1,bounds.width), height = Math.max(1,bounds.height);
        const halfSpan = this.manifest.motion.orthographicSpan / 2;
        const aspect = width / height;
        Object.assign(this.camera,{
            left:-halfSpan*Math.max(1,aspect),right:halfSpan*Math.max(1,aspect),
            bottom:-halfSpan*Math.max(1,1/aspect),top:halfSpan*Math.max(1,1/aspect)
        });
        this.camera.updateProjectionMatrix();
        this.renderer.setSize(width,height,false);
    }

    resetView() {
        this.setPlaying(false);
        this.controls.reset(); // Clear pending control state before restoring the review camera.
        this.camera.position.fromArray(this.motionPose.camera);
        this.camera.zoom = 1;
        this.camera.updateProjectionMatrix();
        this.controls.enableDamping = false;
        this.controls.target.set(0,0,0);
        this.controls.update();
        this.updateLight();
        this.elapsed = 0;
    }

    zoomBy(factor) {
        this.setPlaying(false);
        this.camera.zoom = THREE.MathUtils.clamp(this.camera.zoom/factor,this.controls.minZoom,this.controls.maxZoom);
        this.camera.updateProjectionMatrix();
    }

    updateLight() {
        this.keyLight.position.fromArray(this.motionPose.sun).multiplyScalar(8);
    }

    setMode(mode) {
        if (!['scientific','artistic'].includes(mode) || !this.keyLight || this.mode === mode && this.elapsed != null) return;
        this.mode = mode;
        const scientific = mode === 'scientific';
        this.keyLight.intensity = 2.25;
        this.fillLight.intensity = 0.025;
        this.elements.scientific.setAttribute('aria-pressed',String(scientific));
        this.elements.artistic.setAttribute('aria-pressed',String(!scientific));
        this.elements.turntable.hidden = !scientific;
        this.elements.sweep.hidden = scientific;
        this.elements['mode-note'].textContent = scientific
            ? `Fixed historical Sun direction at JD ${this.manifest.motion.historicalEpochTdbJd} TDB. The camera circles Mars while the illumination stays fixed.`
            : 'The illustrative survey light circles Mars to reveal relief. The review camera holds its preset during playback.';
        this.element.dataset.appearance = mode;
        this.resetView();
    }

    toggleTurntable() { if (this.mode === 'scientific') this.setPlaying(!this.playing); }
    toggleSweep() { if (this.mode === 'artistic') this.setPlaying(!this.playing); }
    reduceMotion() { if (this.elements) this.setPlaying(false); }

    setPlaying(playing) {
        this.playing = playing;
        const scientific = this.mode === 'scientific';
        if (playing && !scientific) {
            this.camera.position.fromArray(this.manifest.motion.artistic.camera);
            this.controls.target.set(0,0,0);
            this.controls.update();
        }
        this.elements.turntable.setAttribute('aria-pressed',String(playing && scientific));
        this.elements.sweep.setAttribute('aria-pressed',String(playing && !scientific));
        this.elements.turntable.textContent = playing && scientific ? 'Pause turntable' : 'Play turntable';
        this.elements.sweep.textContent = playing && !scientific ? 'Pause light sweep' : 'Play light sweep';
    }

    advanceMotion(delta) {
        if (!this.playing) return;
        const angle = 2*Math.PI*delta/this.manifest.motion.periodSeconds;
        const moving = this.mode === 'scientific' ? this.camera : this.keyLight;
        moving.position.applyAxisAngle(north,angle);
        this.elapsed += delta;
    }

    snapshot() {
        return {
            ...super.snapshot(),
            turntable:!!this.playing && this.mode === 'scientific',
            sweep:!!this.playing && this.mode === 'artistic',
            periodSeconds:this.manifest?.motion.periodSeconds ?? null,
            elapsedSeconds:this.elapsed ?? null,
            lightDirection:this.keyLight?.position.clone().normalize().toArray() ?? null
        };
    }

    releaseScene() {
        super.releaseScene();
        this.playing = false;
        this.elapsed = null;
    }
}
