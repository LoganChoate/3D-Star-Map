import * as THREE from '../vendor/three/build/three.module.js';
import { MarsAssetTrial } from './MarsAssetTrial.js';

const north = new THREE.Vector3(0,1,0);
const bodies = {
    phobos:{key:'phobos',title:'Phobos',bodyId:'moon:mars:i'},
    deimos:{key:'deimos',title:'Deimos',bodyId:'moon:mars:ii'}
};

// GMMSRF01 retains indexed float32 positions in kilometers, signed-normalized
// int16 normals, uint32 triangle corners and one float32 reflectance per facet.
// The negative sentinel marks unknown reflectance. Expand only the selected
// body for drawing so adjacent facets keep their independent measurements.
function surfaceMesh(buffer, manifest) {
    const header = new DataView(buffer);
    const signature = new TextDecoder().decode(new Uint8Array(buffer,0,8));
    const vertices = header.getUint32(8,true), faces = header.getUint32(12,true);
    const normalOffset = 16 + vertices*12;
    const indexOffset = Math.ceil((normalOffset + vertices*6)/4)*4;
    const albedoOffset = indexOffset + faces*12;
    if (signature !== 'GMMSRF01' || vertices !== manifest.asset.vertices || faces !== manifest.asset.triangles
        || albedoOffset + faces*4 !== buffer.byteLength) throw new Error('The local surface layout is invalid.');
    const xyz = new Float32Array(buffer,16,vertices*3);
    const normals = new Int16Array(buffer,normalOffset,vertices*3);
    const indices = new Uint32Array(buffer,indexOffset,faces*3);
    const values = new Float32Array(buffer,albedoOffset,faces);
    const position = new Float32Array(faces*9), normal = new Int16Array(faces*9), reflectance = new Float32Array(faces*3);
    const radius = manifest.geometry.outerRadiusKm;
    let minSquared = Infinity, maxSquared = 0;
    for (let i=0; i<xyz.length; i+=3) {
        const d2 = xyz[i]**2 + xyz[i+1]**2 + xyz[i+2]**2;
        minSquared = Math.min(minSquared,d2);
        maxSquared = Math.max(maxSquared,d2);
    }
    if (!(Math.abs(Math.sqrt(maxSquared)-radius) < .00001
          && Math.abs(Math.sqrt(minSquared)-manifest.geometry.minimumRadiusKm) < .00001))
        throw new Error('Moon radius bounds differ from the reviewed shape.');
    let reported = 0;
    for (let face=0; face<faces; face++) {
        const value = values[face];
        if (value >= 0 && value <= 1) reported++;
        else if (value !== -1) throw new Error('Invalid surface reflectance.');
        for (let corner=3*face; corner<3*face+3; corner++) {
            const source = indices[corner]*3, target = corner*3;
            if (source >= xyz.length) throw new Error('Invalid surface triangle.');
            position[target] = xyz[source]/radius;
            position[target+1] = xyz[source+1]/radius;
            position[target+2] = xyz[source+2]/radius;
            normal[target] = normals[source];
            normal[target+1] = normals[source+1];
            normal[target+2] = normals[source+2];
            reflectance[corner] = value < 0 ? manifest.reflectance.missingFillLinear : value;
        }
    }
    if (reported !== manifest.asset.reportedFaces) throw new Error('The reflectance mask differs from the reviewed source.');
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position',new THREE.BufferAttribute(position,3));
    geometry.setAttribute('normal',new THREE.BufferAttribute(normal,3,true));
    geometry.setAttribute('facetReflectance',new THREE.BufferAttribute(reflectance,1));
    geometry.boundingSphere = new THREE.Sphere(new THREE.Vector3(),1);
    const material = new THREE.MeshLambertMaterial({color:0xffffff});
    material.onBeforeCompile = shader => {
        shader.vertexShader = shader.vertexShader.replace('#include <common>',
            '#include <common>\nattribute float facetReflectance;\nvarying float vReflectance;')
            .replace('#include <color_vertex>','#include <color_vertex>\nvReflectance = facetReflectance;');
        shader.fragmentShader = shader.fragmentShader.replace('#include <common>',
            '#include <common>\nvarying float vReflectance;')
            .replace('#include <color_fragment>','#include <color_fragment>\ndiffuseColor.rgb *= vReflectance;');
    };
    const mesh = new THREE.Mesh(geometry,material);
    mesh.name = manifest.body.id;
    mesh.castShadow = mesh.receiveShadow = true;
    return mesh;
}

export class MartianMoonAssetTrial extends MarsAssetTrial {
    constructor(options,key) {
        super(options,bodies[key]);
        this.manifestUrl = new URL(`../data/martian-moons/${key}.json`,import.meta.url);
    }

    get openingMode() { return this.key === 'phobos' ? 'artistic' : 'scientific'; }
    get motionPose() { return this.manifest.motion[this.rig]; }
    get lead() { return 'Orbit the source shape or play an eight-second inspection.'; }
    get surfaceNote() { return 'Ernst et al. reconstructed these shapes and relative facet reflectances from spacecraft imaging.'; }
    get motionNote() {
        return this.key === 'deimos' ? 'Light gray marks the 37.5% of surface area with unknown reflectance.'
            : 'Mars fully eclipses Phobos at the saved epoch. Use Artistic lighting to explore the terrain.';
    }

    validManifest(m) {
        const pose = p => [p?.camera,p?.sun].every(v=>Array.isArray(v) && v.length === 3 && v.every(Number.isFinite))
            && Math.abs(Math.hypot(...p.camera)-5) < .001 && Math.abs(Math.hypot(...p.sun)-1) < .001;
        return super.validManifest(m) && m.asset.format === 'GMMSRF01' && m.asset.vertices > 0
            && m.geometry.outerRadiusKm > m.geometry.minimumRadiusKm && m.geometry.minimumRadiusKm > 0
            && m.motion.periodSeconds === 8 && pose(m.motion.scientific) && pose(m.motion.artistic)
            && (this.key === 'phobos' ? m.solarVisibility === 'total-eclipse' && pose(m.motion.litTurntable)
                && m.motion.scientific.sunEnergy === 0 && m.reflectance.reportedAreaFraction === 1
                : m.solarVisibility === 'sunlit' && m.motion.scientific.sunEnergy > 0
                && m.reflectance.missingFillLinear > 0 && m.reflectance.reportedAreaFraction < 1);
    }

    async readModel() {
        const reply = await window.galaxySurfaces?.read(this.bodyId);
        if (!reply || reply.status === 'unavailable') {
            const error = new Error(`The local ${this.title} surface pack is not installed.`);
            error.code = 'LOCAL_SURFACE_MISSING';
            throw error;
        }
        if (reply.status !== 'available' || !(reply.bytes instanceof Uint8Array))
            throw new Error('The workstation surface pack could not be verified.');
        const {buffer,byteOffset,byteLength} = reply.bytes;
        return byteOffset === 0 && byteLength === buffer.byteLength ? buffer : buffer.slice(byteOffset,byteOffset+byteLength);
    }

    decodeModel(buffer,manifest) { return surfaceMesh(buffer,manifest); }

    inspectModel() {
        const {asset,geometry} = this.manifest;
        this.geometryInfo = {meshes:1,vertices:asset.vertices,triangles:asset.triangles,radiusUnits:1,
            minimumRadius:geometry.minimumRadiusKm/geometry.outerRadiusKm,maximumRadius:1,
            reportedFaces:asset.reportedFaces,missingFaces:asset.triangles-asset.reportedFaces};
        this.radius = 1;
        this.textureInfo = [];
    }

    createScene() {
        super.createScene();
        this.scene.background.set(0);
        this.renderer.toneMapping = THREE.AgXToneMapping;
        this.renderer.toneMappingExposure = 2**.85;
        this.renderer.shadowMap.enabled = true;
        this.keyLight.castShadow = true;
        // Orbiting the camera leaves both the moon and a fixed Sun in place.
        // Reuse the shadow map until a lamp actually changes direction.
        this.keyLight.shadow.autoUpdate = false;
        this.keyLight.shadow.needsUpdate = true;
        this.keyLight.shadow.mapSize.set(1024,1024);
        Object.assign(this.keyLight.shadow.camera,{left:-1.04,right:1.04,top:1.04,bottom:-1.04,near:6,far:10});
        this.keyLight.shadow.camera.updateProjectionMatrix();
        this.keyLight.shadow.normalBias = .0015;
        this.keyLight.shadow.bias = -.00015;
    }

    updateLight() {
        super.updateLight();
        this.keyLight.shadow.needsUpdate = true;
    }

    setMode(mode) {
        if (!this.keyLight || !['scientific','artistic'].includes(mode) || (this.mode === mode && this.elapsed != null)) return;
        this.rig = mode === 'artistic' && this.key === 'phobos' ? 'litTurntable' : mode;
        super.setMode(mode);
        const eclipse = this.key === 'phobos' && mode === 'scientific';
        this.keyLight.intensity = this.motionPose.sunEnergy;
        this.fillLight.intensity = 0;
        this.elements.turntable.hidden = eclipse || (this.key === 'deimos' && mode === 'artistic');
        this.elements.sweep.hidden = mode === 'scientific';
        this.elements['mode-note'].textContent = eclipse
            ? 'Total eclipse by Mars at JD 2461370.5 TDB. Direct sunlight is zero. Reflected light and atmospheric scattering are outside this view.'
            : mode === 'scientific' ? 'Sunlight stays fixed at JD 2461370.5 TDB while the camera circles Deimos.'
            : this.key === 'phobos' ? 'The lit turntable carries a lamp around Phobos with the camera. The survey sweep moves the lamp with the camera held still.'
            : 'The survey light circles Deimos while the camera holds its position.';
    }

    setPlaying(playing) {
        this.playing = playing;
        const sweeping = this.rig === 'artistic';
        this.elements.turntable.setAttribute('aria-pressed',String(playing && !sweeping));
        this.elements.sweep.setAttribute('aria-pressed',String(playing && sweeping));
        this.elements.turntable.textContent = playing && !sweeping ? 'Pause turntable' : 'Play turntable';
        this.elements.sweep.textContent = playing && sweeping ? 'Pause light sweep' : 'Play light sweep';
    }

    startRig(rig) {
        if (this.rig !== rig) {
            this.rig = rig;
            this.resetView();
        }
        this.setPlaying(!this.playing);
        if (this.playing && this.rig === 'artistic') {
            this.camera.position.fromArray(this.motionPose.camera);
            this.controls.update();
        }
    }

    toggleTurntable() {
        if (!this.elements.turntable.hidden) this.startRig(this.mode === 'scientific' ? 'scientific' : 'litTurntable');
    }

    toggleSweep() { if (!this.elements.sweep.hidden) this.startRig('artistic'); }

    advanceMotion(delta) {
        if (!this.playing) return;
        const angle = 2*Math.PI*delta/this.manifest.motion.periodSeconds;
        if (this.rig !== 'artistic') this.camera.position.applyAxisAngle(north,angle);
        if (this.rig !== 'scientific') {
            this.keyLight.position.applyAxisAngle(north,angle);
            this.keyLight.shadow.needsUpdate = true;
        }
        this.elapsed += delta;
    }

    snapshot() {
        return {...super.snapshot(),rig:this.rig ?? null,turntable:!!this.playing && this.rig !== 'artistic',
            sweep:!!this.playing && this.rig === 'artistic',directLight:this.keyLight?.intensity ?? null,
            reportedAreaFraction:this.manifest?.reflectance.reportedAreaFraction ?? null};
    }

    releaseScene() {
        this.keyLight?.shadow.dispose();
        super.releaseScene();
        this.rig = null;
    }
}
