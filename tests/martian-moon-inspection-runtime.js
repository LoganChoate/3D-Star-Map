// Runs in the actual application window with local-only networking.
window.__verifyMartianMoons = async function ({expectAssets} = {}) {
    const {explorer, inspector, narration} = window.galaxyMap;
    const assert = (test, message) => { if (!test) throw new Error(message); };
    const el = id => document.getElementById(id);
    const click = element => {
        assert(element && !element.disabled && element.getClientRects().length, 'Expected a visible enabled control');
        element.click();
    };
    const row = id => document.querySelector(`#ex-object-list [data-object-id="${id}"]`);
    const related = id => document.querySelector(`#inspection-related [data-related-id="${id}"]`);
    const ready = async id => {
        assert(await inspector.ready && inspector.body.id === id, `Could not open ${id}`);
        assert(el('unified-inspector').dataset.bodyId === id && narration.snapshot().contentId === id, 'Narration or panel identity is stale.');
    };
    const wait = async (predicate, label) => {
        const deadline = performance.now() + 12000;
        while (!predicate() && performance.now() < deadline) await new Promise(r=>setTimeout(r,30));
        assert(predicate(),typeof label==='function' ? label() : label);
    };
    const readPixels = trial => {
        trial.renderer.render(trial.scene,trial.camera);
        const gl = trial.renderer.getContext();
        const width = Math.min(gl.drawingBufferWidth,256), height = Math.min(gl.drawingBufferHeight,256);
        const bytes = new Uint8Array(width*height*4);
        gl.readPixels(Math.floor((gl.drawingBufferWidth-width)/2), Math.floor((gl.drawingBufferHeight-height)/2),
            width,height,gl.RGBA,gl.UNSIGNED_BYTE,bytes);
        let hash = 2166136261, peak = 0, bright = 0;
        for (let i=0; i<bytes.length; i+=16) {
            const value = Math.max(bytes[i],bytes[i+1],bytes[i+2]);
            peak = Math.max(peak,value);
            if (value>16) bright++;
            hash = Math.imul(hash ^ value,16777619) >>> 0;
        }
        return {hash, peak, bright};
    };
    const select = (id, value) => {
        const control = el(id);
        control.value = value;
        control.dispatchEvent(new Event('change',{bubbles:true}));
    };
    const ids = {phobos:'moon:mars:i',deimos:'moon:mars:ii'};
    const solar = 'solar:mars';
    const record = {mapEpoch:2451545,closeUpEpoch:2461370.5,moons:{}};
    const checkMotion = async (trial, button, movingCamera, movingLight) => {
        click(button);
        const before = trial.snapshot(), first = readPixels(trial);
        await wait(()=>trial.snapshot().elapsedSeconds > before.elapsedSeconds + .22, () => {
            const state = trial.snapshot();
            return 'Inspection playback did not advance: ' + JSON.stringify({body:trial.key,rig:state.rig,control:button.id,
                playing:trial.playing,status:state.status,suspended:state.suspended,visibility:document.visibilityState,
                focused:document.hasFocus(),frames:[before.frameCount,state.frameCount],raf:trial.animationFrame ?? null,
                elapsed:[before.elapsedSeconds,state.elapsedSeconds]});
        });
        click(button);
        const after = trial.snapshot(), last=readPixels(trial);
        const moved = (a,b) => Math.hypot(...a.map((v,i)=>v-b[i])) > 1e-5;
        assert(moved(before.camera,after.camera)===movingCamera,'Unexpected inspection camera motion.');
        assert(moved(before.lightDirection,after.lightDirection)===movingLight,'Unexpected inspection light motion.');
        assert(last.hash!==first.hash && Math.max(last.bright,first.bright)>20,'Motion did not change the rendered terrain.');
        return {elapsedSeconds:after.elapsedSeconds,cameraMoves:movingCamera,lightMoves:movingLight,before:first,after:last};
    };
    const inspect = async (key, openedAt) => {
        await ready(ids[key]);
        const catalog = el('inspection-catalog').textContent;
        assert(catalog.includes('2000 Jan 1') && catalog.includes('2461370.5') && catalog.includes('Mars-centered ICRF'),
            'The map epoch and body-relative review epoch must both be labeled.');
        const available = inspector.status==='ready';
        if (expectAssets !== undefined) assert(available===expectAssets,`Wrong surface availability for ${key}: ${inspector.status}`);
        const result = record.moons[key] = {available,firstOpenMs:performance.now()-openedAt};
        if (!available) {
            assert(inspector.status==='unavailable' && !inspector.activeTrial && el('inspection-information-only'), 'Surface loss must fall back to the retained dossier.');
            click(el('inspection-retry'));
            await ready(ids[key]);
            assert(inspector.status==='unavailable' && !el('inspection-pane').hidden && !el('inspection-controls').childElementCount,
                'Offline retry must retain catalog access without leaving stale controls.');
            result.retryKeptCatalog = true;
            return;
        }
        const trial = inspector.activeTrial, opening = trial.snapshot(), phobos = key==='phobos';
        result.opening = {mode:opening.mode,rig:opening.rig,triangles:opening.geometry.triangles,
            reportedAreaFraction:opening.reportedAreaFraction,missingFaces:opening.geometry.missingFaces};
        assert(opening.periodSeconds===8 && opening.geometry.triangles===(phobos ? 786432 : 196608),'Incorrect local mesh or inspection period.');
        assert(opening.mode===(phobos?'artistic':'scientific') && opening.directLight>0,'Incorrect opening lighting.');
        assert(opening.geometry.missingFaces===(phobos ? 0 : 72596),'Incorrect missing-reflectance mask.');
        if (!phobos) assert(document.getElementById('unified-inspector').textContent.includes('37.5%'),'Deimos coverage legend missing.');
        result.turntable = await checkMotion(trial,el(key+'-trial-turntable'),true,phobos);
        if (phobos) {
            click(el('phobos-trial-scientific'));
            const eclipse = result.historical = readPixels(trial);
            assert(trial.snapshot().directLight===0 && eclipse.peak<=4 && el('phobos-trial-mode-note').textContent.includes('eclipse'),
                'Historical eclipse must be explicitly labeled and dark.');
        }
        click(el(key+'-trial-artistic'));
        result.sweep = await checkMotion(trial,el(key+'-trial-sweep'),false,true);
    };
    try {
        if (inspector.isOpen) click(el('inspection-close'));
        click(el('ex-mode-solar'));
        click(el('ex-measure-clear'));
        for (const [key,id] of Object.entries(ids)) {
            click(document.querySelector('[data-preset="mars-moons"]'));
            select('ex-measure-from',solar);
            select('ex-measure-to',id);
            const expected = key==='phobos'?9514.498:23450.473;
            const measured = explorer.measurement.result.km;
            assert(Math.abs(measured-expected)<.001,'Map measurement has the wrong frame or epoch.');
            record[key+'MapDistanceKm'] = measured;
            const moon = explorer.solarObjects.find(b=>b.id===id);
            const projected = explorer.worldPosition(moon).project(explorer.camera);
            assert(Math.abs(projected.x)<1 && Math.abs(projected.y)<1 && Math.abs(projected.z)<1,'Moon is outside its system preset.');
            click(row(id));
            click(el('ex-focus-selected'));
            const canvas = el('ex-canvas'), rect = canvas.getBoundingClientRect();
            const point = explorer.worldPosition(moon).project(explorer.camera);
            const parent = explorer.worldPosition(explorer.solarObjects.find(b=>b.id===solar)).project(explorer.camera);
            const separation=Math.hypot((point.x-parent.x)*rect.width/2,(point.y-parent.y)*rect.height/2);
            assert(separation>20,'Focused moon must be independently pickable from Mars.');
            canvas.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
            assert(!explorer.selectedObject,'Focused selection must clear before picking the marker.');
            const picked=explorer.pickAt(rect.left+(point.x+1)*rect.width/2,rect.top+(1-point.y)*rect.height/2);
            assert(picked===id && explorer.selectedObject?.id===id,'Hit testing the focused marker selected a different body.');
            record[key+'FocusSeparationPixels']=separation;
        }
        click(el('ex-measure-clear'));
        click(row(solar)); await ready(solar);
        const phobosOpenedAt = performance.now();
        click(related(ids.phobos)); await inspect('phobos',phobosOpenedAt);
        const deimosOpenedAt = performance.now();
        click(related(ids.deimos)); await inspect('deimos',deimosOpenedAt);
        assert(!inspector.trials.phobos.renderer,'Inactive Phobos renderer retained GPU resources.');
        click(el('inspection-close'));
        assert(!explorer.suspended && !inspector.trials.deimos.renderer,'Closing failed to restore the map.');
        const search = el('ex-search');
        search.value = 'PHOBOS'; search.dispatchEvent(new Event('input',{bubbles:true}));
        click(document.querySelector(`[data-search-object-id="${ids.phobos}"]`));
        const first = inspector.ready;
        click(related(ids.deimos));
        await Promise.all([first,ready(ids.deimos)]);
        assert(inspector.body.id===ids.deimos && !inspector.trials.phobos.renderer,'A late load replaced the newer selection.');
        click(related(solar)); await ready(solar);
        assert(!inspector.trials.deimos.renderer && !inspector.trials.phobos.renderer,'Returning to Mars retained moon graphics.');
        record.released = Object.fromEntries(Object.keys(ids).map(key=>[key,{
            rendererReleased:!inspector.trials[key].renderer,
            lastRelease:inspector.trials[key].snapshot().lastRelease
        }]));
        record.searchSwitchReturnPassed = true;
        return record;
    } finally {
        if (inspector.isOpen) click(el('inspection-close'));
        click(el('ex-mode-atlas'));
    }
};
