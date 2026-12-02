// Run inside the real Windows package with networking unavailable.
window.__verifyVenus = async function () {
    const {inspector,narration} = window.galaxyMap;
    const el = id => document.getElementById(id);
    const assert = (condition,message) => { if (!condition) throw new Error(message); };
    const distance = (a,b) => Math.hypot(...a.map((value,index) => value-b[index]));
    const delay = ms => new Promise(resolve => setTimeout(resolve,ms));
    const begin = performance.now();
    el('ex-mode-solar').click();
    el('ex-measure-clear').click();
    const open = () => document.querySelector('#ex-object-list [data-object-id="solar:venus"]').click();
    open();
    assert(await inspector.ready && inspector.status==='ready','Venus did not open via Solar System');
    assert(inspector.body.id==='solar:venus' && narration.snapshot().contentId==='solar:venus','Venus lost its stable catalog identity');
    const trial = inspector.activeTrial;
    const initial = trial.snapshot();
    assert(initial.view==='surface' && initial.textures[0].width===4096 && initial.geometry.triangles===1046528,
        'Magellan did not load the approved mesh and 4K image');
    assert(initial.periodSeconds===24 && !initial.turntable,'Magellan turntable starts in the wrong state');
    assert(document.querySelector('.venus-gap-key').children.length===4,'Magellan gap key or lander markers are missing');
    assert(initial.renderer.geometries<=3 && initial.renderer.textures<=1,'Magellan GPU budget exceeded');
    const results = {firstOpenMs:Math.round(performance.now()-begin),surface:initial,repeats:[],landers:{}};
    const change = async (view,ready=true) => {
        const start = performance.now();
        const selector = el('venus-view');
        selector.value = view;
        selector.dispatchEvent(new Event('change',{bubbles:true}));
        const opened = await trial.ready;
        assert(opened===ready,`Unexpected result opening ${view}`);
        return Math.round(performance.now()-start);
    };
    const pixels = globe => {
        globe.renderer.render(globe.scene,globe.camera);
        const gl = globe.renderer.getContext();
        const n = Math.min(gl.drawingBufferWidth,gl.drawingBufferHeight,512);
        const data = new Uint8Array(n*n*4);
        gl.readPixels((gl.drawingBufferWidth-n)>>1,(gl.drawingBufferHeight-n)>>1,n,n,gl.RGBA,gl.UNSIGNED_BYTE,data);
        let hash=2166136261, lit=0;
        for (let i=0;i<data.length;i+=16) {
            const rgb = (data[i]<<16) | (data[i+1]<<8) | data[i+2];
            hash = Math.imul(hash^rgb,16777619)>>>0;
            if (data[i]+data[i+1]+data[i+2]>80) lit++;
        }
        assert(lit>1000,'Venus rendered an empty center');
        return hash;
    };
    const motion = async () => {
        const globe = trial.globe, before = globe.snapshot(), still = pixels(globe);
        const button = globe.elements.turntable;
        assert(button===el('venus-trial-turntable') && !button.disabled,
            `${trial.snapshot().view} turntable control is missing or disabled`);
        button.click();
        assert(globe.snapshot().turntable,`${trial.snapshot().view} did not start its turntable`);
        const deadline = performance.now()+6000;
        while (distance(before.camera,globe.snapshot().camera)<.65 && performance.now()<deadline) await delay(45);
        const after = globe.snapshot();
        const cameraTravel = distance(before.camera,after.camera);
        const imageChanged = still!==pixels(globe);
        assert(after.frameCount>before.frameCount && cameraTravel>=.65 && imageChanged,
            `${trial.snapshot().view} turntable check: playing ${after.turntable}, traveled ${cameraTravel}, drew ${after.frameCount-before.frameCount} frames, image changed ${imageChanged}`);
        trial.reduceMotion();
        assert(!globe.snapshot().turntable,'Reduced motion did not pause the turntable');
        el('venus-trial-home').click();
        assert(distance(before.camera,globe.snapshot().camera)<1e-6,'Reset did not restore the reviewed view');
        return {frames:after.frameCount-before.frameCount,visibleMotion:true,reducedMotionPaused:true};
    };

    results.surfaceMotion = await motion();
    results.cloudOpenMs = await change('clouds');
    const clouds = results.clouds = trial.snapshot();
    assert(clouds.textures[0].width===2880 && clouds.geometry.triangles===65024 &&
        clouds.coverage>.281 && clouds.coverage<.283,'Incorrect measured cloud globe');
    const east = 337.07599*Math.PI/180, north = -2.20986*Math.PI/180;
    const spacecraft = [Math.cos(north)*Math.cos(east),Math.sin(north),-Math.cos(north)*Math.sin(east)];
    assert(distance(clouds.camera,spacecraft.map(value=>4*value))<.001,
        'Clouds did not open at the approved Akatsuki observation angle');
    assert(clouds.lastRelease.geometries===3 && clouds.lastRelease.textures===1,'Surface was not released');
    assert(document.querySelector('.venus-gap-key').textContent.includes('Screened out or unobserved') &&
        el('inspection-controls').textContent.includes('June 16, 2016'),
        'Cloud gaps or the observation date are missing');
    results.cloudMotion = await motion();
    assert(![...el('venus-view').options].some(option=>option.value==='venera-14') &&
        !await trial.selectView('venera-14') && trial.snapshot().view==='clouds',
        'The Venera 14 photo view is still selectable');
    assert(el('inspection-sources').textContent.includes('Venera 14 mission archive record'),
        'Removing the Venera 14 photos should preserve its mission reference');
    results.venera14PhotoViewRemoved = true;
    for (const [view,width,height] of [['venera-13',2201,476]]) {
        const ms = await change(view), state = trial.snapshot();
        const local = document.querySelector('.venus-panorama img[src^="blob:"]');
        const locator = document.querySelector('.venus-panorama img[src$="-locator.png"]');
        assert(local?.naturalWidth===width && local.naturalHeight===height && state.photoSize.join()===`${width},${height}`,
            'The bundled Venera 13 panorama failed to decode');
        await locator.decode();
        assert(locator.naturalWidth===320 && locator.naturalHeight===320 &&
            document.querySelector('.venus-panorama a').href.startsWith('https://nssdc.gsfc.nasa.gov/'),
            'Landing locator or archive citation is missing');
        assert(!trial.globe && !el('venus-trial-canvas'),'Visiting the landing site left a globe renderer active');
        assert(inspector.body.id==='solar:venus' && narration.snapshot().contentId==='solar:venus','Landing site changed Venus identity');
        results.landers[view] = {ms,dimensions:state.photoSize,localDecode:state.status==='ready',locator:true};
    }
    const releasedPhoto = trial.photoUrl;
    const first = trial.selectView('clouds');
    const second = trial.selectView('surface');
    assert(await second && !await first && trial.snapshot().view==='surface','An obsolete view replaced the newest selection');
    if (releasedPhoto) assert(await fetch(releasedPhoto).then(() => false,() => true),'The previous panorama URL was retained');
    results.rapidSwitchAndPhotoRelease = true;

    const fetchLocal = window.fetch;
    try {
        window.fetch = (url,...args) => String(url).endsWith('/venus/clouds.glb')
            ? Promise.resolve(new Response(null,{status:404})) : fetchLocal(url,...args);
        await change('clouds',false);
        assert(inspector.isOpen && trial.status==='error' && el('inspection-catalog').textContent.includes('solar:venus'),
            'Unavailable view hid catalog data');
    } finally { window.fetch = fetchLocal; }
    trial.retry.click();
    assert(await trial.ready && trial.snapshot().view==='clouds','Missing cloud view could not be retried');
    results.missingGlobeRetry = true;
    for (const view of ['venera-13','surface','clouds','surface']) {
        const ms = await change(view,results.landers[view]?.localDecode ?? true);
        const state = trial.snapshot();
        assert(!state.renderer || (state.renderer.geometries<=3 && state.renderer.textures<=1),
            'Repeated visits increased active GPU resources');
        results.repeats.push({view,ms,renderer:state.renderer ?? null});
    }
    el('inspection-close').click();
    assert(!inspector.isOpen && !trial.globe && !trial.photoUrl,'Returning to the map left a Venus view resident');
    open();
    assert(await inspector.ready && inspector.activeTrial.snapshot().view==='surface','Venus did not reopen on Magellan');
    results.reopenedOnMagellan = true;
    return results;
};
