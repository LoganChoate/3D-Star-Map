// Runs inside the real packaged executable only when --verify-offline is given.
// The normal application entrypoint creates its real window, renderer and data.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');

exports.attach = function attach(app, session, outputDirectory) {
  const output = path.resolve(outputDirectory);
  fs.mkdirSync(output, { recursive: true });
  const runId = new Date().toISOString().replace(/[:.]/g, '-');
  const stem = path.join(output, `offline-${runId}`);
  const evidence = {
    runId,
    scope: 'Installed or packaged executable startup, graphics, navigation and body inspection including Venus with application networking unavailable',
    appVersion: app.getVersion(),
    isPackaged: app.isPackaged,
    executable: process.execPath,
    resources: process.resourcesPath,
    appPath: app.getAppPath(),
    versions: process.versions,
    networkMode: 'Electron offline network emulation plus HTTP/HTTPS/WS/WSS request cancellation',
    networkLimit: 'Application session only; the host network adapter remains connected. navigator.onLine is recorded but is not a reliable signal of session emulation. Local speech events do not prove audible output or operating-system speech networking; verify those separately.',
    messages: [],
    requests: [],
    checks: {},
    stage: 'startup',
    stageHistory: [{stage:'startup',at:new Date().toISOString()}],
    status: 'running'
  };
  let finished = false;
  let testing = false;
  let probing = false;
  const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
  let timeout;
  const stage = name => {
    evidence.stage = name;
    evidence.stageHistory.push({stage:name,at:new Date().toISOString()});
  };
  const finish = error => {
    if (finished) return;
    finished = true;
    clearTimeout(timeout);
    evidence.status = error ? 'failed' : 'passed';
    if (error) evidence.error = error.stack || String(error);
    fs.writeFileSync(`${stem}.json`, JSON.stringify(evidence, null, 2));
    console.log(JSON.stringify({ status: evidence.status, evidence: `${stem}.json`, screenshot: evidence.screenshot, error: evidence.error }));
    app.exit(error ? 1 : 0);
  };
  timeout = setTimeout(() => finish(new Error(`Packaged offline verification did not finish within 300 seconds (stage: ${evidence.stage})`)), 300000);

  // Electron uses only the most recently registered callback. This harness owns
  // the deny-and-record callback in verification mode; normal --offline has its
  // own callback in main.js. Neither changes machine-wide network settings.
  session.webRequest.onBeforeRequest({ urls: ['http://*/*', 'https://*/*', 'ws://*/*', 'wss://*/*'] }, (details, callback) => {
    evidence.requests.push({ url: details.url, resourceType: details.resourceType, intentionalProbe: probing, cancelled: true });
    callback({ cancel: true });
  });
  process.on('uncaughtException', finish);
  process.on('unhandledRejection', finish);

  try {
    assert.equal(app.isPackaged, true, 'Run the built executable, not development Electron');
    // Resolve and load the actual shipped dependency tree, even though offline
    // mode correctly skips the network update check.
    const updater = require('electron-updater');
    assert.equal(typeof updater.autoUpdater.checkForUpdatesAndNotify, 'function');
    evidence.checks.updater = {
      loaded: true,
      path: require.resolve('electron-updater'),
      version: require('electron-updater/package.json').version
    };
  } catch (error) {
    finish(error);
    return;
  }

  app.on('browser-window-created', (_event, win) => {
    win.webContents.on('console-message', (_event, level, message, line, source) => {
      evidence.messages.push({ level, message, line, source, intentionalProbe: probing });
      if (message === '3D Star Map Explorer initialized successfully' && !testing) {
        testing = true;
        verifyWindow(win).catch(finish);
      }
    });
    win.webContents.on('render-process-gone', (_event, details) => finish(new Error(`Renderer exited: ${JSON.stringify(details)}`)));
    win.webContents.on('did-fail-load', (_event, code, description, url, isMainFrame) => {
      if (isMainFrame) finish(new Error(`Main document failed to load: ${code} ${description} ${url}`));
    });
  });

  async function verifyMercuryGlobeSelection(win) {
    const evaluate = code => win.webContents.executeJavaScript(code);
    const view = () => evaluate('window.galaxyMap.inspector.activeTrial.snapshot().view');
    const point = (lon,lat) => evaluate(`(() => {
      const {camera,canvas} = window.galaxyMap.inspector.activeTrial.surface;
      const lon=${lon}*Math.PI/180, lat=${lat}*Math.PI/180;
      const v=camera.position.clone().set(Math.cos(lat)*Math.cos(lon),Math.sin(lat),-Math.cos(lat)*Math.sin(lon));
      const near=v.dot(camera.position)>0;
      v.multiplyScalar(1+7/2439.4).project(camera);
      const r=canvas.getBoundingClientRect();
      return {x:Math.round(r.left+(1+v.x)*r.width/2),y:Math.round(r.top+(1-v.y)*r.height/2),near};
    })()`);
    const send = async (type,{x,y},pressed=false) => {
      win.webContents.sendInputEvent({type,x,y,...(pressed ? {button:'left',clickCount:1} : {})});
      await delay(25);
    };
    const click = async p => {
      await send('mouseMove',p);
      await send('mouseDown',p,true);
      await send('mouseUp',p,true);
    };
    const ready = () => evaluate('window.galaxyMap.inspector.activeTrial.ready');
    const doBack = async () => {
      const pos = await evaluate(`(() => {
        const r=document.querySelector('.mercury-view-controls button').getBoundingClientRect();
        return {x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)};
      })()`);
      await click(pos);
      assert.equal(await ready(),true);
      assert.equal(await view(),'globe','Back to globe failed');
    };
    win.focus();
    win.webContents.focus();
    const origin = await point(175,44);
    assert.equal(origin.near,true);
    const before = await evaluate('window.galaxyMap.inspector.activeTrial.surface.camera.position.toArray()');
    await send('mouseDown',origin,true);
    const away = {...origin,x:origin.x+35};
    await send('mouseMove',away,true);
    await send('mouseUp',away,true);
    assert.equal(await view(),'globe','Dragging from a Caloris patch entered it');
    const after = await evaluate('window.galaxyMap.inspector.activeTrial.surface.camera.position.toArray()');
    assert.notDeepEqual(before,after,'Dragging stopped orbiting the globe');
    const rotatedRim = await point(175,44);
    assert.notDeepEqual(rotatedRim,origin,'Region projection did not follow globe rotation');
    await send('mouseMove',{...rotatedRim,x:rotatedRim.x-2});
    await send('mouseMove',rotatedRim);
    const hover = await evaluate(`({
      cursor:document.getElementById('mercury-trial-canvas').style.cursor,
      target:document.elementFromPoint(${rotatedRim.x},${rotatedRim.y})?.id
    })`);
    assert.equal(hover.cursor,'pointer','Pointer did not highlight the visible Caloris region: '+JSON.stringify({rotatedRim,hover}));
    await click(rotatedRim);
    assert.equal(await ready(),true);
    assert.equal(await view(),'rim','Visible rim click mapped to the wrong Caloris view');
    await doBack();
    await click(await point(171,32));
    assert.equal(await ready(),true);
    assert.equal(await view(),'interior','Visible interior click mapped to the wrong Caloris view');
    await doBack();
    await click(await point(173,38));
    assert.equal(await view(),'globe','A click between regions opened a close-up');
    await evaluate(`(() => {
      const s=window.galaxyMap.inspector.activeTrial.surface;
      s.camera.position.multiplyScalar(-1);
      s.controls.update();
      s.camera.updateMatrixWorld();
    })()`);
    const hidden = await point(175,44);
    assert.equal(hidden.near,false);
    await click(hidden);
    assert.equal(await view(),'globe','A click selected a region through the globe');
    await evaluate("document.getElementById('mercury-trial-home').click()");
    return {rim:'passed after native drag',interior:'passed',backgroundIgnored:true,
      farSideIgnored:true,dragStillOrbits:true,backToGlobe:true};
  }

  async function verifyWindow(win) {
    await win.webContents.executeJavaScript('document.fonts.ready.then(() => true)');
    stage('foreground');
    const windowState = async () => ({
      visible:win.isVisible(),minimized:win.isMinimized(),focused:win.isFocused(),
      document:await win.webContents.executeJavaScript('({visibility:document.visibilityState,hidden:document.hidden,focused:document.hasFocus()})')
    });
    evidence.checks.windowBeforeVerification = await windowState();
    // A Windows launcher may start the native process hidden. Real RAF and
    // native-input checks require an explicitly visible, focused test window.
    // Keep the production renderer's normal background throttling unchanged.
    if (win.isMinimized()) win.restore();
    win.show();win.focus();win.webContents.focus();
    const foregroundDeadline = Date.now()+5000;
    do {
      evidence.checks.verificationWindow = await windowState();
      const state = evidence.checks.verificationWindow;
      if (state.visible && !state.minimized && !state.document.hidden && state.document.focused) break;
      await delay(50);
    } while (Date.now()<foregroundDeadline);
    assert.equal(evidence.checks.verificationWindow.visible,true,'Packaged verification requires a visible native window');
    assert.equal(evidence.checks.verificationWindow.document.hidden,false,'Packaged verification requires visible render frames');
    assert.equal(evidence.checks.verificationWindow.document.focused,true,'Packaged verification requires focused native input');
    stage('renderer');
    await delay(1800);
    evidence.checks.renderer = await win.webContents.executeJavaScript(`(() => {
      const r = window.starRenderer;
      const uniforms = r?.starsMesh?.material?.uniforms;
      return {
        title: document.title, url: location.href, online: navigator.onLine,
        fullCatalogCount: r?.fullStarData?.length,
        geometryCount: r?.starsMesh?.geometry?.attributes?.position?.count,
        attributes: Object.fromEntries(['position', 'color', 'size', 'starParams'].map(name => {
          const attribute = r?.starsMesh?.geometry?.getAttribute(name);
          return [name, {present: !!attribute, count: attribute?.count, finite: attribute ? attribute.array.every(Number.isFinite) : false}];
        })),
        webgl: !!r?.renderer?.getContext(), frameCount: r?.renderer?.info?.render?.frame,
        canvasWidth: r?.canvas?.width, canvasHeight: r?.canvas?.height,
        loadingHidden: getComputedStyle(document.getElementById('loading-indicator')).display === 'none',
        errorNotification: document.querySelector('.app-notification.error')?.textContent || null,
        searchInput: !!document.getElementById('search-input'),
        hasSol: r?.fullStarData?.some(s => s.name === 'Sol'),
        gsapVersion: window.gsap?.version,
        fontsStatus: document.fonts.status,
        fontFaces: [...document.fonts].map(font => ({family:font.family, status:font.status, weight:font.weight})),
        bodyFont: getComputedStyle(document.body).fontFamily,
        titleFont: getComputedStyle(document.querySelector('h1')).fontFamily,
        styleSheets: [...document.styleSheets].map(s => s.href),
        remoteResources: performance.getEntriesByType('resource').filter(e => /^(https?|wss?):/.test(e.name)).map(e => e.name),
        scripts: [...document.scripts].map(s => s.src).filter(Boolean),
        hiddenUtilityWorks: getComputedStyle(document.getElementById('route-buttons-container')).display === 'none',
        minPointSize: uniforms?.minPointSize?.value,
        maxPointSize: uniforms?.maxPointSize?.value,
        pixelRatio: uniforms?.pixelRatio?.value,
        starComposerOffscreen: r?.starComposer?.renderToScreen === false,
        blendTextureID: r?.blendPass?.textureID
      };
    })()`);
    const r = evidence.checks.renderer;
    // navigator.onLine reflects the host adapter on this Electron version even
    // when session network emulation is offline. Keep the raw value; failed
    // Chromium session requests below provide the actual network evidence.
    assert.equal(r.fullCatalogCount, 117735);
    assert.ok(r.geometryCount > 0);
    for (const [name, attribute] of Object.entries(r.attributes)) {
      assert.equal(attribute.present, true, `${name} attribute must exist`);
      assert.equal(attribute.count, r.geometryCount, `${name} attribute must cover every displayed star`);
      assert.equal(attribute.finite, true, `${name} attribute must contain only finite values`);
    }
    assert.equal(r.webgl, true);
    assert.ok(r.frameCount > 0);
    assert.equal(r.loadingHidden, true);
    assert.equal(r.errorNotification, null);
    assert.equal(r.searchInput, true);
    assert.equal(r.hasSol, true);
    assert.equal(r.gsapVersion, '3.12.5');
    assert.equal(r.fontsStatus, 'loaded');
    for (const family of ['Inter', 'Press Start 2P']) {
      assert.ok(r.fontFaces.some(font => font.family.replace(/^['\"]|['\"]$/g, '') === family && font.status === 'loaded'), `Bundled ${family} FontFace must actually load`);
    }
    assert.ok(r.styleSheets.length >= 1);
    assert.ok(r.styleSheets.filter(Boolean).every(url => url.startsWith('file:')));
    assert.ok(r.scripts.every(url => url.startsWith('file:')));
    assert.deepEqual(r.remoteResources, []);
    assert.equal(r.hiddenUtilityWorks, true, 'Bundled utility CSS must preserve hidden state');
    assert.equal(r.minPointSize, 2);
    assert.equal(r.maxPointSize, 10);
    assert.ok(r.pixelRatio > 0 && r.pixelRatio <= 2);
    assert.equal(r.starComposerOffscreen, true);
    assert.equal(r.blendTextureID, 'tBase');
    assert.deepEqual(evidence.requests, [], 'Startup must not require any remote assets');
    assert.deepEqual(evidence.messages.filter(m => m.level >= 3), [], 'Renderer must have no startup errors');

    stage('martian-moons');
    const expectationArg = process.argv.find(arg => arg.startsWith('--verify-moon-surfaces='));
    const expectation = expectationArg?.slice('--verify-moon-surfaces='.length);
    assert.ok([undefined, 'present', 'absent'].includes(expectation), 'Unknown Martian moon library expectation');
    const moonOptions = expectation ? {expectAssets: expectation === 'present'} : {};
    const moonTest = fs.readFileSync(path.join(__dirname, 'martian-moon-inspection-runtime.js'), 'utf8');
    await win.webContents.executeJavaScript(moonTest + '\nvoid 0;');
    evidence.checks.martianMoons = await win.webContents.executeJavaScript(
      'window.__verifyMartianMoons(' + JSON.stringify(moonOptions) + ')'
    );
    assert.equal(evidence.requests.length, 0, 'Martian moon inspection must work entirely offline');

    stage('mercury');
    await win.webContents.executeJavaScript(fs.readFileSync(path.join(__dirname, 'mercury-inspection-runtime.js'), 'utf8') + '\nvoid 0;');
    const mercuryMemory = () => app.getAppMetrics()
      .map(({type,memory})=>({type,workingSetKiB:memory.workingSetSize,peakWorkingSetKiB:memory.peakWorkingSetSize}));
    const mercuryStartMemory = mercuryMemory();
    evidence.checks.mercury = await win.webContents.executeJavaScript('window.__verifyMercury({keepOpen:true})');
    evidence.checks.mercury.globeSelection = await verifyMercuryGlobeSelection(win);
    evidence.checks.mercury.memory = {before:mercuryStartMemory,afterSwitching:mercuryMemory()};
    evidence.mercuryScreenshot = `${stem}-mercury.png`;
    fs.writeFileSync(evidence.mercuryScreenshot,(await win.webContents.capturePage()).toPNG());
    await win.webContents.executeJavaScript("document.getElementById('inspection-close').click(); document.getElementById('ex-mode-atlas').click();");
    assert.equal(evidence.requests.length, 0, 'Mercury inspection must work entirely offline');

    stage('venus');
    const venusExpectation = process.argv.find(arg => arg.startsWith('--verify-venus-panoramas='))?.split('=')[1];
    assert.ok([undefined,'present','absent'].includes(venusExpectation),'Unknown Venus panorama library expectation');
    const venusOptions = venusExpectation ? {expectLanders:venusExpectation==='present'} : {};
    const venusMemory = mercuryMemory();
    await win.webContents.executeJavaScript(fs.readFileSync(path.join(__dirname,'venus-inspection-runtime.js'),'utf8') + '\nvoid 0;');
    evidence.checks.venus = await win.webContents.executeJavaScript(`window.__verifyVenus(${JSON.stringify(venusOptions)})`);
    const venusCapture = async view => {
      if (view!=='surface') assert.equal(await win.webContents.executeJavaScript(
        `window.galaxyMap.inspector.activeTrial.selectView(${JSON.stringify(view)})`), evidence.checks.venus.landers[view]?.localDecode ?? true);
      await delay(180);
      const file = `${stem}-venus-${view}.png`;
      fs.writeFileSync(file,(await win.webContents.capturePage()).toPNG());
      return file;
    };
    evidence.checks.venus.screenshots = {};
    for (const view of ['surface','clouds','venera-13','venera-14']) {
      evidence.checks.venus.screenshots[view] = await venusCapture(view);
    }
    evidence.checks.venus.memory = {before:venusMemory,afterSwitching:mercuryMemory()};
    await win.webContents.executeJavaScript("document.getElementById('inspection-close').click(); document.getElementById('ex-mode-atlas').click();");
    assert.equal(evidence.requests.length,0,'Venus inspection must work entirely offline');

    // Drive the real selector's change listener -> UIManager custom event ->
    // script.js preset handler. Wait for render frames to update both materials.
    stage('visual-modes');
    evidence.checks.visualModes = await win.webContents.executeJavaScript(`(async () => {
      const r = window.starRenderer;
      const selector = document.getElementById('visual-preset');
      const before = r.starsMesh.geometry.getAttribute('position').array.slice();
      const records = [];
      for (const mode of ['scientific', 'cinematic']) {
        selector.value = mode;
        selector.dispatchEvent(new Event('change', {bubbles:true}));
        await new Promise((resolve,reject) => {
          const timer=setTimeout(()=>reject(new Error('Visual mode render frames stalled: visibility='+document.visibilityState+', focused='+document.hasFocus())),5000);
          requestAnimationFrame(()=>requestAnimationFrame(()=>{clearTimeout(timer);resolve();}));
        });
        const positions = r.starsMesh.geometry.getAttribute('position').array;
        records.push({
          selected: selector.value, visualMode: r.visualMode,
          bloomEnabled: r.starBloomPass.enabled,
          bloomToggleChecked: document.getElementById('bloom-toggle').checked,
          animationStrength: r.starsMesh.material.uniforms.animationStrength.value,
          bloomAnimationStrength: r.starsBloomMesh.material.uniforms.animationStrength.value,
          minPointSize: r.starsMesh.material.uniforms.minPointSize.value,
          maxPointSize: r.starsMesh.material.uniforms.maxPointSize.value,
          coordinatesUnchanged: positions.length === before.length && positions.every((value, i) => value === before[i])
        });
      }
      return records;
    })()`);
    for (const mode of evidence.checks.visualModes) {
      const cinematic = mode.selected === 'cinematic';
      assert.equal(mode.visualMode, mode.selected);
      assert.equal(mode.bloomEnabled, cinematic);
      assert.equal(mode.bloomToggleChecked, cinematic);
      assert.equal(mode.animationStrength, cinematic ? 1 : 0);
      assert.equal(mode.bloomAnimationStrength, cinematic ? 1 : 0);
      assert.equal(mode.minPointSize, 2);
      assert.equal(mode.maxPointSize, 10);
      assert.equal(mode.coordinatesUnchanged, true);
    }
    assert.deepEqual(evidence.checks.visualModes.map(mode => mode.selected), ['scientific', 'cinematic']);
    assert.deepEqual(evidence.messages.filter(m => m.level >= 3), [], 'Visual mode switching must not produce renderer errors');

    stage('star-field');
    const screenshot = await win.webContents.capturePage();
    evidence.screenshot = `${stem}.png`;
    fs.writeFileSync(evidence.screenshot, screenshot.toPNG());
    // A broad image-level regression guard catches viewport-sized bright disks
    // in the real default catalog view. The focused GPU fixture separately
    // checks exact point diameter. Exclude the overlay/title/status from this
    // measurement so UI text cannot determine the result.
    const size = screenshot.getSize();
    const pixels = screenshot.toBitmap();
    let sampled = 0;
    let bright = 0;
    const startX = Math.min(400, Math.floor(size.width / 2));
    for (let y = 90; y < size.height - 35; y++) {
      for (let x = startX; x < size.width - 20; x++) {
        const i = (y * size.width + x) * 4;
        if ((pixels[i] + pixels[i + 1] + pixels[i + 2]) / 3 > 100) bright++;
        sampled++;
      }
    }
    evidence.checks.defaultView = { width: size.width, height: size.height, sampledPixels: sampled, brightPixels: bright, brightFraction: bright / sampled };
    assert.ok(sampled > 10000);
    assert.ok(bright > 10, 'The rendered field must contain visible star pixels');
    assert.ok(bright / sampled < 0.2, 'Oversized bright markers must not obscure the default field');

    // Exercise the real production camera animation with the bundled GSAP,
    // then verify it finishes and restores normal controls while offline.
    stage('camera-animation');
    evidence.checks.cameraAnimation = await win.webContents.executeJavaScript(`new Promise((resolve, reject) => {
      const r = window.starRenderer;
      const before = r.camera.position.clone();
      const destination = before.clone().addScaledVector(r.camera.up, 2);
      const timer = setTimeout(() => reject(new Error('Camera animation timed out')), 6000);
      r.animateCameraTo(r.controls.target.clone(), destination, () => {
        clearTimeout(timer);
        resolve({distanceMoved: r.camera.position.distanceTo(before), destinationError: r.camera.position.distanceTo(destination), controlsEnabled: r.activeControls.enabled});
      });
    })`);
    assert.ok(evidence.checks.cameraAnimation.distanceMoved > 1);
    assert.ok(evidence.checks.cameraAnimation.destinationError < 0.01);
    assert.equal(evidence.checks.cameraAnimation.controlsEnabled, true);
    assert.equal(evidence.requests.length, 0, 'Offline camera interaction must not fetch remote assets');

    stage('atlas-interactions');
    // Earlier map-level suites select objects in order to inspect filters,
    // measurements and routes. Those selections now open the unified view.
    // Dismiss it through its normal Return button between map actions, just as
    // a user would. No product API or implementation is replaced. Disconnect
    // this diagnostic before testing the complete native inspection flow below.
    await win.webContents.executeJavaScript(`(() => {
      window.__offlineMapReturns=[];
      window.__offlineMapReturnObserver=new MutationObserver(() => {
        const inspector=window.galaxyMap.inspector,button=document.getElementById('inspection-close');
        if(inspector?.isOpen&&button){
          const objectId=inspector.body?.id;
          button.click();
          window.__offlineMapReturns.push({objectId,closed:!inspector.isOpen,method:'Normal Return button click between legacy map actions'});
        }
      });
      window.__offlineMapReturnObserver.observe(document.body,{childList:true,subtree:true});
    })()`);
    let interactionsFinished = false;
    const interactionsPromise = win.webContents.executeJavaScript(`import('./tests/interaction-runtime.js').then(module => module.verifyInteractions())`);
    interactionsPromise.then(() => { interactionsFinished = true; }, () => { interactionsFinished = true; });
    while (!interactionsFinished) {
      const pointer = await win.webContents.executeJavaScript('window.__verificationPointer || null');
      if (pointer) {
        win.webContents.sendInputEvent({ type: 'mouseMove', ...pointer });
        win.webContents.sendInputEvent({ type: 'mouseDown', ...pointer, button: 'left', clickCount: 1 });
        win.webContents.sendInputEvent({ type: 'mouseUp', ...pointer, button: 'left', clickCount: 1 });
        await new Promise(resolve => setTimeout(resolve, 30));
        await win.webContents.executeJavaScript('window.__verificationPointer = null');
      }
      await new Promise(resolve => setTimeout(resolve, 30));
    }
    evidence.checks.interactions = await interactionsPromise;
    assert.deepEqual(evidence.messages.filter(message => message.level >= 3), [], 'Actual interaction checks must not produce application errors');
    assert.equal(evidence.requests.length, 0, 'Interaction checks must remain offline');
    evidence.interactionScreenshot = `${stem}-interactions.png`;
    fs.writeFileSync(evidence.interactionScreenshot, (await win.webContents.capturePage()).toPNG());

    stage('exploration-and-nearby');
    let explorationFinished = false;
    evidence.explorationScreenshots = {};
    const explorationPromise = win.webContents.executeJavaScript(`(async () => {
      const exploration=await import('./tests/exploration-runtime.js').then(module=>module.verifyExploration());
      const nearby=await import('./tests/nearby-runtime.js').then(module=>module.verifyNearbyExpansion({nativeBridge:true}));
      return {exploration,nearby};
    })()`);
    explorationPromise.then(() => { explorationFinished = true; }, () => { explorationFinished = true; });
    while (!explorationFinished) {
      const request = await win.webContents.executeJavaScript('window.__explorationVerification || null');
      if (request) {
        if (request.kind === 'input') {
          for (const input of request.events) {
            win.webContents.sendInputEvent(input);
            await delay(30);
          }
        } else if (request.kind === 'resize') {
          assert.ok(Number.isInteger(request.width) && request.width>=400 && request.width<=4000);
          assert.ok(Number.isInteger(request.height) && request.height>=400 && request.height<=4000);
          win.setContentSize(request.width,request.height);
          await delay(100);
        } else if (request.kind === 'screenshot') {
          assert.match(request.name, /^[a-z-]+$/);
          const file = `${stem}-${request.name}.png`;
          fs.writeFileSync(file, (await win.webContents.capturePage()).toPNG());
          evidence.explorationScreenshots[request.name] = file;
        } else throw new Error('Unexpected exploration verification request');
        await win.webContents.executeJavaScript('window.__explorationVerification = null');
      }
      await delay(30);
    }
    const explorationResults = await explorationPromise;
    evidence.checks.exploration = explorationResults.exploration;
    evidence.checks.nearbyExpansion = explorationResults.nearby;
    assert.deepEqual(evidence.messages.filter(message => message.level >= 3), [], 'Exploration must not produce application errors');
    assert.equal(evidence.requests.length, 0, 'Exploration must use bundled assets while offline');

    stage('scientific');
    evidence.checks.scientific = await win.webContents.executeJavaScript("import('./tests/scientific-runtime.js').then(module => module.verifyScientificPipeline())");
    evidence.scientificScreenshot = `${stem}-scientific-quality.png`;
    fs.writeFileSync(evidence.scientificScreenshot, (await win.webContents.capturePage()).toPNG());
    assert.deepEqual(evidence.messages.filter(message => message.level >= 3), [], 'Scientific metadata and quality controls must not produce application errors');
    assert.equal(evidence.requests.length, 0, 'Scientific catalog metadata must load and work offline');

    evidence.checks.mapReturns = await win.webContents.executeJavaScript(`(() => {
      window.__offlineMapReturnObserver.disconnect();delete window.__offlineMapReturnObserver;
      if(window.galaxyMap.inspector.isOpen)document.getElementById('inspection-close').click();
      return window.__offlineMapReturns;
    })()`);
    assert.ok(evidence.checks.mapReturns.length>0,'Map checks must exercise selection and the normal inspection Return action');
    assert.ok(evidence.checks.mapReturns.every(item=>item.closed),'Normal Return must close every intermediate inspection');

    stage('unified-inspection');
    win.setContentSize(1400,900);
    await win.webContents.executeJavaScript(fs.readFileSync(path.join(__dirname,'earth-inspection-runtime.js'),'utf8'));
    await win.webContents.executeJavaScript(fs.readFileSync(path.join(__dirname,'unified-inspection-runtime.js'),'utf8'));
    let unifiedFinished=false,unifiedResult,unifiedError;
    win.webContents.executeJavaScript('window.__verifyUnifiedInspection()').then(value=>{unifiedResult=value;unifiedFinished=true;},error=>{unifiedError=error;unifiedFinished=true;});
    evidence.inspectionScreenshots={};
    while(!unifiedFinished){
      const request=await win.webContents.executeJavaScript('window.__unifiedRequest || null');
      if(request){
        if(request.kind==='input'){
          for(const input of request.events){win.webContents.sendInputEvent(input);await delay(25);}
        }else if(request.kind==='resize'){
          assert.ok(Number.isInteger(request.width)&&request.width>=400&&request.width<=4000);
          assert.ok(Number.isInteger(request.height)&&request.height>=400&&request.height<=4000);
          win.setContentSize(request.width,request.height);await delay(100);
        }else if(request.kind==='screenshot'){
          assert.match(request.name,/^[a-z-]+$/);
          const file=`${stem}-${request.name}.png`;
          fs.writeFileSync(file,(await win.webContents.capturePage()).toPNG());evidence.inspectionScreenshots[request.name]=file;
        }else if(request.kind==='media'){
          if(!win.webContents.debugger.isAttached())win.webContents.debugger.attach('1.3');
          await win.webContents.debugger.sendCommand('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:request.reduce?'reduce':'no-preference'}]});
        }else if(request.kind==='visibility'){
          assert.ok(request.durationMs>=100&&request.durationMs<=1000,'Visibility check must remain bounded');
          const sample=()=>win.webContents.executeJavaScript('({hidden:document.hidden,visual:window.galaxyMap.inspector.activeTrial?.snapshot(),narration:window.galaxyMap.narration.snapshot()})');
          let hiddenStart,hiddenEnd;
          try{win.hide();await delay(100);hiddenStart=await sample();await delay(request.durationMs);hiddenEnd=await sample();}
          finally{win.show();win.focus();win.webContents.focus();}
          await win.webContents.executeJavaScript('window.__unifiedHostResult='+JSON.stringify({hiddenStart,hiddenEnd}));
        }else throw new Error('Unexpected unified inspection verification request');
        await win.webContents.executeJavaScript('window.__unifiedRequest=null');
      }
      await delay(25);
    }
    if(unifiedError){
      evidence.checks.unifiedPartial=await win.webContents.executeJavaScript('({stage:window.__unifiedProgress,partial:window.__unifiedPartial})');
      const file=`${stem}-unified-failure.png`;fs.writeFileSync(file,(await win.webContents.capturePage()).toPNG());evidence.inspectionFailureScreenshot=file;
      throw unifiedError;
    }
    evidence.checks.unifiedInspection=unifiedResult;
    if(win.webContents.debugger.isAttached())win.webContents.debugger.detach();
    assert.deepEqual(evidence.messages.filter(message=>message.level>=3),[],'Unified inspection must not produce renderer errors');
    assert.equal(evidence.requests.length,0,'Sun, Moon, Earth, catalog and narration controls must not request remote application resources');
    evidence.checks.finalRemoteResources=await win.webContents.executeJavaScript("performance.getEntriesByType('resource').filter(e=>/^(https?|wss?):/.test(e.name)).map(e=>e.name)");
    assert.deepEqual(evidence.checks.finalRemoteResources,[]);

    stage('network-probes');
    probing = true;
    evidence.checks.networkProbe = await win.webContents.executeJavaScript(`(async () => {
      try { await fetch('https://example.com/galaxy-map-offline-probe', {cache: 'no-store'}); return {blocked:false}; }
      catch (error) { return {blocked:true, error:String(error)}; }
    })()`);
    assert.equal(evidence.checks.networkProbe.blocked, true, 'Deliberate network request must fail');
    // Session.fetch uses Chromium networking without a document's CSP or CORS,
    // so its rejection confirms the network guard independently of page policy.
    try {
      await session.fetch('https://example.com/galaxy-map-offline-session-probe', { cache: 'no-store' });
      evidence.checks.sessionNetworkProbe = { blocked: false };
    } catch (error) {
      evidence.checks.sessionNetworkProbe = { blocked: true, error: String(error) };
    }
    assert.equal(evidence.checks.sessionNetworkProbe.blocked, true, 'Chromium session network request must fail outside page CSP/CORS');
    evidence.checks.sessionNetworkProbe.cancellationObserved = evidence.requests.some(request => request.url === 'https://example.com/galaxy-map-offline-session-probe' && request.intentionalProbe && request.cancelled);
    assert.equal(evidence.checks.sessionNetworkProbe.cancellationObserved, true, 'Network cancellation callback must observe the session probe');
    evidence.checks.startupRemoteRequests = evidence.requests.filter(request => !request.intentionalProbe).length;
    evidence.updatePolicy = 'main.js enters this harness in its explicit offline branch, which skips network update checks; the shipped updater module was loaded and checked above';
    stage('complete');
    finish();
  }
};
