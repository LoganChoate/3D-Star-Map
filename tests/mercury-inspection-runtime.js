// Runs inside the packaged renderer while the application session is offline.
window.__verifyMercury = async function ({keepOpen=false} = {}) {
    const {inspector,narration} = window.galaxyMap;
    const assert = (condition,message) => { if (!condition) throw new Error(message); };
    const el = id => document.getElementById(id);
    const wait = ms => new Promise(resolve=>setTimeout(resolve,ms));
    const near = (a,b) => Math.hypot(...a.map((number,i)=>number-b[i]))<1e-5;
    const start = performance.now();
    el('ex-mode-solar').click();
    el('ex-measure-clear').click();
    document.querySelector('#ex-object-list [data-object-id="solar:mercury"]').click();
    assert(await inspector.ready && inspector.status==='ready','Mercury did not open via Solar System');
    assert(inspector.body.id==='solar:mercury' && narration.snapshot().contentId==='solar:mercury','Mercury identity did not reach narration');
    assert(el('inspection-catalog').textContent.includes('crater-wall registration'),'Missing registration limits');
    const trial = inspector.activeTrial;
    const initial = trial.snapshot();
    assert(initial.view==='globe' && initial.locatorWindows===2 && initial.periodSeconds===24,'Incorrect opening globe or locator');
    assert(initial.textures.some(t=>t.width===4096&&t.height===2048),'The 4K globe texture did not load');
    assert(initial.geometry.radiusUnits===1 && !initial.turntable,'Mercury relief or motion starts incorrectly');
    const results = {firstGlobeOpenMs:Math.round(performance.now()-start),globe:initial,regions:{},repeats:[]};
    const sample = surface => {
        surface.renderer.render(surface.scene,surface.camera);
        const gl = surface.renderer.getContext();
        const w = Math.min(128,gl.drawingBufferWidth), h = Math.min(128,gl.drawingBufferHeight);
        const pixels = new Uint8Array(w*h*4);
        gl.readPixels((gl.drawingBufferWidth-w)>>1,(gl.drawingBufferHeight-h)>>1,w,h,gl.RGBA,gl.UNSIGNED_BYTE,pixels);
        let hash=2166136261, bright=0;
        for (let i=0;i<pixels.length;i+=4) {
            const value = pixels[i];
            if (value>22) bright++;
            hash = Math.imul(hash^value,16777619)>>>0;
        }
        assert(bright>100,'Mercury view is too dark or empty');
        return hash;
    };
    const change = async (view,expected=true) => {
        const started = performance.now();
        const selector = el('mercury-region');
        selector.value = view;
        selector.dispatchEvent(new Event('change',{bubbles:true}));
        assert((await trial.ready)===expected,`Unexpected result opening ${view}`);
        return Math.round(performance.now()-started);
    };
    const verifyMotion = async (button,movingCamera) => {
        const surface = trial.surface, before = surface.snapshot(), still = sample(surface);
        const statsStart = performance.now();
        el(button).click();
        const deadline = performance.now()+12000;
        while (surface.elapsed<.32 && performance.now()<deadline) await wait(35);
        el(button).click();
        const after = surface.snapshot(), statsElapsed = performance.now()-statsStart;
        assert(surface.elapsed>=.32 && still!==sample(surface),`${surface.view} ${button} did not advance the visible image`);
        assert(near(before.camera,after.camera)!==movingCamera && near(before.lightDirection,after.lightDirection)===movingCamera,
            'Camera or light moved incorrectly');
        return {elapsedSeconds:after.elapsedSeconds,cameraMoves:movingCamera,lightMoves:!movingCamera,
            sampledFrames:after.frameCount-before.frameCount,measuredMs:Math.round(statsElapsed)};
    };
    let complete = false;
    try {
        results.globeOrbit = await verifyMotion('mercury-trial-turntable',true);
        el('mercury-trial-home').click();
        assert(near(initial.camera,trial.snapshot().camera),'Reset failed to return to the globe opening pose');
        for (const view of ['rim','interior']) {
            const openMs = await change(view);
            const opened = trial.snapshot();
            assert(opened.view===view && opened.periodSeconds===8 && opened.textures[0].width===2048,'Wrong Caloris view or texture loaded');
            assert(opened.lastRelease?.geometries>0 && opened.lastRelease.textures>0,'Previous view was not released');
            const orbit = await verifyMotion('mercury-trial-turntable',true);
            el('mercury-trial-artistic').click();
            const sweep = await verifyMotion('mercury-trial-sweep',false);
            results.regions[view] = {openMs,opened,orbit,sweep};
            assert(inspector.body.id==='solar:mercury' && narration.snapshot().contentId==='solar:mercury','A region changed catalog identity');
        }
        const fetch = window.fetch;
        try {
            window.fetch = (source,...args) => String(source).endsWith('/mercury/rim.glb')
                ? Promise.resolve(new Response(null,{status:404}))
                : fetch(source,...args);
            await change('rim',false);
            assert(inspector.isOpen && trial.status==='error' && el('inspection-catalog').textContent.includes('solar:mercury'),
                'Unavailable patch lost its catalog dossier');
        } finally { window.fetch = fetch; }
        trial.retry.click();
        assert(await trial.ready && trial.snapshot().view==='rim','View retry did not recover from missing terrain');
        results.failedLoadAndRetry = true;
        const stale = trial.selectView('interior');
        const newest = trial.selectView('globe');
        assert(await newest && !await stale && trial.snapshot().view==='globe','A superseded terrain load won the race');
        results.supersededLoad = true;
        for (const view of ['rim','interior','globe','rim','globe']) {
            const ms = await change(view);
            const state = trial.snapshot();
            assert(state.renderer.geometries<=3 && state.renderer.textures<=3,'Repeated view switching accumulated GPU resources');
            results.repeats.push({view,ms,renderer:state.renderer,released:state.lastRelease});
        }
        el('mercury-trial-turntable').click();
        trial.reduceMotion();
        assert(!trial.snapshot().turntable,'Reduced motion did not pause the orbit');
        results.reducedMotion = true;
        el('inspection-close').click();
        assert(!inspector.isOpen && trial.status==='closed' && !document.querySelector('#mercury-trial-canvas'),
            'Returning to the map did not release the active surface');
        results.closeReleased = trial.lastRelease;
        document.querySelector('#ex-object-list [data-object-id="solar:mercury"]').click();
        assert(await inspector.ready && inspector.activeTrial.snapshot().view==='globe','Mercury did not reopen on the globe');
        complete = true;
        return results;
    } finally {
        if (!(keepOpen && complete)) {
            if (inspector.isOpen) el('inspection-close').click();
            el('ex-mode-atlas').click();
        }
    }
};
