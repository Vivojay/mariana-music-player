(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  function pairLink(value, mode) {
    let link;
    try { link = new URL(value); } catch { throw new Error('Paste the private invitation printed by web session.'); }
    if (link.protocol !== 'http:' || link.hostname !== '127.0.0.1' || !link.port ||
        link.username || link.password || link.pathname !== '/' || !/^#pair=[\w-]{43}$/.test(link.hash))
      throw new Error('Use the 127.0.0.1 invitation from Mariana on this computer.');
    link.search = mode === 'flow' ? '?view=flow' : '';
    return link.href;
  }
  const launch = byId('native-invitation');
  if (launch) {
    launch.onsubmit = event => {
      event.preventDefault();
      try {
        const input = byId('native-invitation-url');
        const url = pairLink(input.value.trim(), document.body.dataset.mode);
        input.value = '';
        window.location.assign(url);
      } catch (error) { byId('native-invitation-note').textContent = error.message; }
    };
    return;
  }
  if (!byId('native-workspace')) return;
  const invitation = new URLSearchParams(location.hash.slice(1)).get('pair');
  const pairStatus = byId('pair-status');
  const queryOptions = new URLSearchParams(location.search);
  const publicLink = queryOptions.get('public') === '1';
  const resuming = publicLink && queryOptions.has('resume');
  const allowed = right => !capabilities.rights || capabilities.rights.includes(right);
  history.replaceState(null, '', location.pathname + location.search);
  if (!window.MarianaCommandInput?.mount || !globalThis.MarianaLibraryView?.mount) {
    pairStatus.textContent = 'The command or library controls failed to load. Open the terminal invitation in a regular browser tab.';
    return;
  }
  const output = byId('native-log'), note = byId('native-message'), pending = byId('native-pending');
  const catalog = [];
  let token, timer, lastJob, busy = false;
  let browserAction, policyVersion = 0, revoking = false;
  const approval = byId('native-approval'), sessionTime = byId('native-session-time');
  const browserNotice = byId('native-browser-notice'), revoke = byId('native-revoke');
  const commands = [...document.querySelectorAll('#native-transport button, #paired-accounts button'), ...byId('native-command').querySelectorAll('input,button')];
  const lyricView = globalThis.MarianaListeningLyrics?.mount({paired:true,
    request:(command,occurrence,lyricsTicket) => submitJob('command',{command,occurrence,lyricsTicket})});
  const videos = byId('native-videos');
  function offerVideos(rows) {
    if (!videos?.showModal) return;
    if (videos.open) videos.close();
    const list = videos.querySelector('ol');
    list.replaceChildren();
    if (!rows?.length) return;
    const queue = rows[0].command.startsWith('queue ');
    videos.querySelector('h2').textContent = queue ? 'Add to queue' : 'Play a video';
    for (const row of rows) {
      const item = document.createElement('li'), button = document.createElement('button');
      button.textContent = row.title;
      button.onclick = () => { videos.close(); void send(row.command); };
      item.append(button);
      list.append(item);
    }
    videos.showModal();
  }
  const consoleView = globalThis.MarianaPairedConsole?.mount(byId('native-console'));
  const flow = globalThis.MarianaPairedFlow?.mount({byId, send:sendControl, clock,
    coverRequest:key => api('current-image',token,{key}), streamRequest:data => api('stream-times',token,data)});
  const home = globalThis.MarianaPairedHome?.mount({
    root:byId('native-home-content'), request:() => api('homepage',token), submit:text => send(text,true),
    requestMedia:id => api('homepage-media',token,{id}),
    requestArtwork:(key,signal) => api('homepage-image',token,{key},signal),
    openCollection:key => showPanel(key), canOpenCollection:key => panelAvailable(key),
  });
  const collections = globalThis.MarianaCollections?.mount({
    root:byId('native-collections'), request:data => api('collections',token,data),
    submit:(command,binding) => send(command,false,undefined,binding),
  });
  const similar = globalThis.MarianaPairedSimilar?.mount({
    root:byId('native-similar'), request:data => api('similarity',token,data),
    submit:(command,key) => send(command,true,key),
  });
  let shownMedia = {};
  const explore = globalThis.MarianaExplore?.mount({
    request:data => api('explore',token,data), send:command => send(command), current:() => shownMedia,
  });
  const collectionPanels = new Set(['queue','playlists','albums','favorites','live']);
  const nav = [...byId('native-flow-nav').querySelectorAll('button[data-panel]')];
  const switches = [...document.querySelectorAll('.top nav button[data-mode]')];
  let panel = 'commands', capabilities = {}, collectionTimer = null, libraryPreview = false;
  function panelAvailable(key) {
    if (key === 'discover' && !allowed('library')) return false;
    if (key === 'studio' && !allowed('studio') && !allowed('video') && !allowed('clips')) return false;
    if (key === 'home') return capabilities.homepage && Boolean(home);
    if (key === 'library') return capabilities.library;
    if (key === 'similar') return capabilities.similarity && Boolean(similar);
    if (collectionPanels.has(key)) return capabilities.collections && Boolean(collections);
    return ['commands','discover','studio','rooms','settings'].includes(key);
  }
  function showPanel(key, force = false, target) {
    if (!panelAvailable(key)) return;
    if (!force && panel === key) return;
    panel = key;
    if (key !== 'commands') libraryPreview = false;
    const isFlow = document.body.dataset.mode === 'flow';
    document.body.dataset.nativePanel = key;
    for (const button of nav) {
      button.hidden = !panelAvailable(button.dataset.panel);
      if (button.dataset.panel === key) button.setAttribute('aria-current','page');
      else button.removeAttribute('aria-current');
    }
    byId('native-home').hidden = !isFlow || key !== 'home';
    byId('native-library').hidden = !isFlow || (key !== 'library' && !libraryPreview);
    byId('native-collections').hidden = !isFlow || !collectionPanels.has(key);
    byId('native-similar').hidden = !isFlow || key !== 'similar';
    byId('native-command-card').hidden = !isFlow || key !== 'commands';
    for (const name of ['discover','studio','rooms','settings']) {
      const target = byId('native-' + name);
      if (target) target.hidden = !isFlow || key !== name;
    }
    if (isFlow && token && key === 'home') home?.show();
    else home?.hide();
    clearInterval(collectionTimer);
    if (isFlow && token && collectionPanels.has(key)) {
      void collections?.show(key);
      collectionTimer = setInterval(() => { if (!busy) void collections?.refresh(); }, 6500);
    } else collections?.hide?.();
    if (isFlow && token && key === 'library') libraryView.search();
    if (isFlow && token && key === 'similar') similar.show(target); else similar?.hide();
  }
  function setView(mode) {
    document.body.dataset.mode = mode;
    for (const btn of switches) btn.setAttribute('aria-pressed', String(btn.dataset.mode === mode));
    consoleView?.setMode(mode);
    explore?.mode(mode);
    showPanel(panel,true);
    if (token) window.scrollTo?.(0,0);
  }
  for (const btn of switches) btn.onclick = () => setView(btn.dataset.mode);
  for (const btn of nav) btn.onclick = () => {
    showPanel(btn.dataset.panel);
    const section = byId(btn.getAttribute('aria-controls'));
    if (!section || section.hidden) return;
    const workspace = byId('native-workspace');
    if (getComputedStyle(workspace).overflowY === 'visible') {
      // Older layouts scroll the document instead of the workspace.
      section.scrollIntoView({block:'start'});
      return;
    }
    const rail = byId('native-flow-nav');
    const compact = window.matchMedia('(max-width: 52rem)').matches;
    const bounds = rail.getBoundingClientRect();
    const item = btn.getBoundingClientRect();
    if (compact) {
      if (item.left < bounds.left) rail.scrollLeft += item.left - bounds.left;
      if (item.right > bounds.right) rail.scrollLeft += item.right - bounds.right;
    } else {
      if (item.top < bounds.top) rail.scrollTop += item.top - bounds.top;
      if (item.bottom > bounds.bottom) rail.scrollTop += item.bottom - bounds.bottom;
    }
    const padding = parseFloat(getComputedStyle(workspace).paddingTop) || 0;
    const offset = section.getBoundingClientRect().top - workspace.getBoundingClientRect().top;
    workspace.scrollTop += offset - (compact ? bounds.height + 12 : padding);
  };
  byId('native-find-similar').onclick = () => {
    if (shownMedia.occurrence) showPanel('similar',true,{occurrence:shownMedia.occurrence,title:shownMedia.title});
  };
  function finish(message) {
    explore?.enable(false);
    lyricView?.allow(false);
    offerVideos(null);
    historyAllowed=false; historyRequest++;
    assist.forget();
    terminalRevision = 0; terminalErrorId = null;
    showError('', '');
    resumeState = null; stateRetries = 0; resetStudio(); token = undefined; clearTimeout(timer); clearInterval(collectionTimer);
    flow?.setEnabled(false); home?.hide(); home?.clear(); collections?.clear(); similar?.clear();
    if (pendingControl) pendingControl.reject(Error(message));
    pendingControl = null;
    browserAction = undefined; browserNotice.textContent = '';
    libraryPreview = false;
    libraryView.clear();
    byId('native-controls').hidden = true; byId('pairing').hidden = true; note.textContent = message;
    if (consoleView) consoleView.clear(); else output.textContent = '';
    byId('native-text').value = '';
  }
  class StateNetworkError extends Error {}
  async function api(path, auth, data = {}, signal) {
    const response = await fetch('/api/' + path, {
      method:'POST', credentials:'omit', cache:'no-store', redirect:'error', referrerPolicy:'same-origin', keepalive:path === 'close',
      headers:{'Content-Type':'application/json', Authorization:'Bearer ' + auth}, body:JSON.stringify(data), signal,
    }).catch(error => {
      if (path === 'state' && error?.name === 'TypeError') throw new StateNetworkError('Host unavailable.');
      throw error;
    });
    if (path === 'video-window' && data.ticket && response.ok) return response.blob();
    if (['homepage-image','current-image'].includes(path) && response.ok) return response.blob();
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || 'Mariana could not complete this request.');
    return result;
  }
  function clock(sec) {
    if (!Number.isFinite(sec)) return '–';
    const total = Math.max(0, Math.floor(sec));
    const mins = Math.floor(total / 60), seconds = String(total % 60).padStart(2,'0');
    return mins < 60 ? mins + ':' + seconds : Math.floor(mins / 60) + ':' + String(mins % 60).padStart(2,'0') + ':' + seconds;
  }
  function showPending(message) {
    pending.textContent = message;
    byId('native-intent-status').textContent = message;
    home?.setPending?.(message);
  }
  function lock(locked) {
    if (locked) assist.dismiss();
    busy = locked;
    for (const control of commands) control.disabled = locked;
    explore?.lock(locked);
    collections?.setBusy(locked); flow?.setBusy(locked); home?.setBusy?.(locked); similar?.setBusy?.(locked);
    for (const control of byId('native-library-results').querySelectorAll('button')) control.disabled = locked;
    byId('native-find-similar').disabled = locked || byId('native-find-similar').hidden;
  }
  let historyAllowed=false, historyRequest=0, tabRecall=true;
  async function pairedHistory(action, quiet=false) {
    const auth=token, id=++historyRequest;
    if (publicLink) {
      if (action==='clear' || action==='off') assist.forget();
      if (action==='off') tabRecall=false;
      if (action==='on' || action==='searches') tabRecall=true;
      if (!quiet) showPending(action==='clear' ? 'Tab history cleared.' : tabRecall ?
        'Suggestions use this tab only. Use recall clear to forget them or recall off to stop.' :
        'Tab recall is off. Use recall on to resume.');
      return;
    }
    if (!historyAllowed) {
      if (action==='clear') assist.forget();
      showPending(action==='clear' ? 'Tab history cleared.' :
        'Session recall only. Saving needs session approval with library and output sharing.');
      return;
    }
    try {
      const result=await api('recall',auth,{action});
      if (id!==historyRequest || token!==auth || !historyAllowed) return;
      if (action==='clear' || action==='off') assist.forget();
      assist.restore(result.lines);
      if (!quiet) showPending(result.message);
    } catch (error) {
      if (!quiet && id===historyRequest && auth===token) showPending(error.message);
    }
  }
  function allowHistory(allowed) {
    if (historyAllowed===allowed) return;
    historyAllowed=allowed;
    if (allowed) void pairedHistory('status',true);
    else { historyRequest++; assist.forget(); editor.value=''; }
  }
  function drawSession(state) {
    const status = state?.mode === 'session' ?
      (state.shareOutput ? 'Approved for this session · Command output shared' : 'Approved for this session · Command output stays in Mariana') :
      'Terminal review for commands beyond transport';
    const message = capabilities.rights
      ? 'Device ' + capabilities.device + ' · ' + (capabilities.rights.join(' · ') || 'View only')
      : status;
    if (approval.textContent !== message) approval.textContent = message;
    sessionTime.textContent = Number.isFinite(state?.expirySeconds) ? 'Session time left ' + clock(state.expirySeconds) : '';
    revoke.hidden = publicLink || state?.mode !== 'session';
    const shared = state?.mode === 'session' && state.shareOutput === true && capabilities.library === true;
    explore?.enable(shared);
    allowHistory(shared && !publicLink);
    lyricView?.allow(shared);
  }
  function applyBrowserAction(action, value) {
    if (action === 'view') {
      if (!['console','flow'].includes(value)) return 'Unknown browser view.';
      setView(value);
      return;
    }
    if (action === 'focus') {
      const targets = new Map([
        ['command',busy ? 'commands-title' : 'native-text'],
        ['search','native-find'], ['library','native-library-query'], ['now','native-title'],
      ]);
      const id = targets.get(value);
      if (!id) return 'Unknown browser focus target.';
      if (value === 'library' && !capabilities.library) return 'This tab has not enabled native library browsing.';
      if (['library','now','search'].includes(value) && document.body.dataset.mode === 'console') setView('flow');
      if (value === 'library') showPanel('library');
      if (['command','search'].includes(value) && document.body.dataset.mode === 'flow') showPanel('commands');
      const target = byId(id);
      target.focus();
      target.scrollIntoView({block:'center'});
      return;
    }
    if (action === 'notice') {
      if (typeof value !== 'string' || !value.trim() || value.length > 500) return 'Invalid terminal message.';
      browserNotice.textContent = value;
      return;
    }
    if (action === 'draft') {
      if (busy) return 'Wait for the current command to finish before drafting another.';
      if (typeof value !== 'string' || !value.trim() || value.length > 2048 || /[\r\n\0]/.test(value))
        return 'Invalid command draft.';
      if (document.body.dataset.mode === 'flow') showPanel('commands');
      assist.dismiss();
      editor.value = value;
      editor.focus();
      editor.setSelectionRange(value.length,value.length);
      editor.scrollIntoView({block:'center'});
      return;
    }
    if (action === 'library') {
      if (!capabilities.library) return 'This tab has not enabled native library browsing.';
      if (document.body.dataset.mode === 'console') setView('flow');
      showPanel('library');
      if (typeof value !== 'string' || value.length > 160 || /[\r\n\0]/.test(value))
        return 'Invalid library search.';
      const query = byId('native-library-query');
      query.value = value;
      query.focus();
      query.scrollIntoView({block:'center'});
      libraryView.search(query.value, true);
      return;
    }
    if (action === 'clear' && (value == null || value === '')) {
      if (consoleView) consoleView.clear(); else output.textContent = '';
      return;
    }
    return 'Unsupported browser action.';
  }
  function receiveBrowserAction(event, auth) {
    if (!event || typeof event.id !== 'string' || !/^[\w-]{1,96}$/.test(event.id)) return;
    if (event.id !== browserAction?.id) {
      browserAction = {id:event.id, error:applyBrowserAction(event.action,event.value)};
    }
    const action = browserAction;
    if (action.sending || action.acknowledged) return;
    action.sending = true;
    void api('browser-ack', auth, {id:action.id,error:action.error}).then(() => {
      action.acknowledged = true;
    }, () => {
      // A later state poll retries delivery of the acknowledgement only.
      action.sending = false;
    });
  }
  const issue = byId('native-command-error');
  let terminalRevision = 0, terminalErrorId = null;
  function showError(summary, details) {
    const disclosure = issue.querySelector('details');
    disclosure.open = false;
    disclosure.hidden = !details;
    issue.querySelector('p').textContent = summary;
    issue.querySelector('pre').textContent = details || '';
    issue.hidden = !summary;
  }
  function draw(result) {
    const state = result.playback || {}, job = result.job;
    if (state.title !== shownMedia.title || state.artist !== shownMedia.artist) {
      let hash = 0;
      for (const character of (state.artist || '') + '/' + (state.title || '')) {
        hash = (Math.imul(hash, 31) + character.codePointAt(0)) >>> 0;
      }
      byId('native-player').dataset.sleeve = state.title ? ['arc', 'fold', 'echo', 'stripe'][hash % 4] : 'arc';
    }
    shownMedia = state;
    const canFind = capabilities.similarity && state.occurrence && state.source === 'local' && state.library_index;
    byId('native-find-similar').hidden = !canFind;
    byId('native-find-similar').disabled = busy || !canFind;
    globalThis.MarianaTerminalTranscript?.setPalette?.(state.terminalPalette);
    for (const key of ['accent','panel','text','muted','background','border','glow']) {
      const color = state.palette?.[key];
      if (/^#[a-f0-9]{6}(?:[a-f0-9]{2})?$/i.test(color || '')) document.documentElement.style.setProperty('--' + key,color);
    }
    byId('native-title').textContent = state.title || 'Nothing playing';
    byId('native-artist').textContent = state.artist || '';
    const playbackError = byId('native-playback-error');
    if (playbackError.textContent !== (state.safe_error || '')) playbackError.textContent = state.safe_error || '';
    playbackError.hidden = !state.safe_error;
    byId('native-position').textContent = [state.display_state,state.source_label,
      window.MarianaPairedConsole?.advisoryLabel?.(state),
      state.queue_position && 'Queue ' + state.queue_position + ' of ' + state.queue_count].filter(Boolean).join(' · ');
    flow?.update(state);
    consoleView?.setPlayback(state);
    if (result.terminalRevision > terminalRevision) {
      if (!result.terminalError) showError('', '');
      terminalRevision = result.terminalRevision;
      if (document.body.dataset.mode === 'flow') {
        if (collectionPanels.has(panel)) void collections?.refresh();
        if (panel === 'similar') similar?.refresh();
      }
    }
    const hostError = result.terminalError;
    const errorKey = hostError ? String(hostError.id) + ':' + Boolean(hostError.details) : null;
    if (hostError && terminalErrorId !== errorKey) {
      terminalErrorId = errorKey;
      showError(hostError.summary,hostError.details);
    }
    if (!job || submitting || (expectedId && job.id !== expectedId)) return;
    if (job.state !== 'done') {
      lock(true); showPending(job.progress || (job.state === 'review' ? 'Review the command in your Mariana terminal.' : 'Running in Mariana…'));
    } else {
      if (lastJob !== job.id) {
        if (job.ok === false) showError(job.output,job.details);
        explore?.job(job);
        if (job.videos && job.ok !== false) offerVideos(job.videos);
        if (job.command === 'lyrics hide') lyricView?.toggle(false);
        if (consoleView) consoleView.appendJob(job);
        else {
          output.textContent = (output.textContent + '\n› ' + job.command + '\n' + job.output).trimStart().slice(-64000);
          output.scrollTop = output.scrollHeight;
        }
        if (collectionPanels.has(panel) && document.body.dataset.mode === 'flow') void collections?.refresh();
        if (panel === 'similar' && document.body.dataset.mode === 'flow' && job.command === 'similar scan --limit 12')
          similar?.refresh();
      }
      if (pendingControl?.id === job.id) {
        const settled = pendingControl; pendingControl = null;
        if (job.ok === true) settled.resolve(); else settled.reject(Error(job.output || 'Control failed.'));
      }
      const restoreFocus = busy && (document.activeElement === document.body || document.activeElement === editor);
      lastJob = job.id; expectedId = null; lock(false); showPending('');
      if (restoreFocus) consoleView?.focus();
    }
  }
  let studioCleanup, pictureKey, pictureURL, pictureTask, pictureRevision, pictureGeneration = 0;
  let retriedPicture = null;
  let pictureDeadline = 0;
  function showCue(text) {
    const caption = byId('picture-caption');
    if (!caption) return;
    caption.textContent = text || '';
    caption.hidden = !text || !byId('picture-cc')?.checked;
  }
  if (byId('picture-cc')) byId('picture-cc').onchange = () => showCue(byId('picture-caption').textContent);
  const picturePanel = byId('picture-output'), expand = byId('picture-expand');
  if (expand && document.fullscreenEnabled && picturePanel?.requestFullscreen) {
    expand.hidden = false;
    document.addEventListener('fullscreenchange', () => {
      expand.textContent = document.fullscreenElement === picturePanel ? 'Exit full screen' : 'Full screen';
    });
    expand.onclick = async () => {
      try {
        if (document.fullscreenElement === picturePanel) await document.exitFullscreen();
        else await picturePanel.requestFullscreen();
      } catch { expand.hidden = true; }
    };
  }
  const pictureOptions = byId('picture-options'), trackSelect = byId('picture-track');
  const pictureFilter = byId('picture-filter'), threshold = byId('picture-threshold');
  const ccEnable = byId('picture-enable');
  let trackList, filterList, transformKey, playAttempt;
  if (trackSelect) trackSelect.onchange = () => {
    const choice = trackSelect.value;
    if (/^[1-9]\d? @\d+\.\d+$/.test(choice)) {
      byId('picture-cc').checked = true;
      return send('captions select ' + choice);
    }
  };
  if (ccEnable) ccEnable.onclick = () => {
    byId('picture-cc').checked = true;
    return send('captions on');
  };
  if (pictureFilter) pictureFilter.onchange = () => send('video filter ' + pictureFilter.value);
  if (threshold) {
    threshold.oninput = () => { byId('picture-threshold-value').textContent = threshold.value + '%'; };
    threshold.onchange = () => send('video filter threshold ' + threshold.value);
  }
  for (const button of document.querySelectorAll('[data-picture-action]')) {
    button.onclick = () => send(button.dataset.pictureAction);
  }
  // A view transform only. Keep captions and the shared media clock outside the crop.
  const zoom = byId('picture-zoom'), focusX = byId('picture-x'), focusY = byId('picture-y');
  function framePicture(reset = false) {
    const video = byId('controller-picture');
    if (!zoom || !focusX || !focusY || !video?.style) return;
    if (reset) {
      zoom.value = '100';
      focusX.value = focusY.value = '50';
    }
    const bound = (input, min, max) => Math.min(max, Math.max(min, Number(input.value) || min));
    const percent = bound(zoom, 100, 300);
    focusX.disabled = focusY.disabled = percent === 100;
    video.style.transformOrigin = percent === 100 ? '' : bound(focusX, 0, 100) + '% ' + bound(focusY, 0, 100) + '%';
    video.style.transform = percent === 100 ? '' : 'scale(' + percent / 100 + ')';
    byId('picture-zoom-value').textContent = percent + '%';
  }
  if (byId('picture-center')) {
    for (const input of [zoom, focusX, focusY]) input.oninput = () => framePicture();
    byId('picture-center').onclick = () => framePicture(true);
  }
  function updatePictureControls(controls, video) {
    if (!pictureOptions || !controls) return;
    pictureOptions.hidden = false;
    const {tracks, captionRevision, captionLoading, captionAvailable, captionEnabled, filter} = controls;
    const stamp = '@' + pictureRevision + '.' + captionRevision;
    const signature = stamp + JSON.stringify(tracks);
    // Keep an open picker intact across ordinary timing polls.
    const newChoices = trackList !== signature;
    if (newChoices) {
      trackList = signature;
      const prompt = new Option(tracks.length ? 'Select a track' : 'No tracks', '');
      prompt.disabled = true;
      trackSelect.replaceChildren(prompt, ...tracks.map(({number,label}) => new Option(label, number + ' ' + stamp)));
    }
    byId('picture-actions').disabled = busy;
    trackSelect.disabled = !tracks.length || captionLoading;
    const selected = tracks.find(track => track.selected);
    if (newChoices || (!busy && document.activeElement !== trackSelect)) {
      trackSelect.value = selected ? selected.number + ' ' + stamp : '';
    }
    ccEnable.hidden = !captionAvailable || captionEnabled || captionLoading;
    byId('picture-track-info').textContent = captionLoading ? 'Loading captions…'
      : controls.captionError ? 'Could not load this track.' : !captionAvailable && tracks.length ? 'Choose a track to load it.' : '';
    byId('picture-caption-group').hidden = !captionAvailable || captionLoading;
    byId('picture-caption-delay').textContent = controls.captionOffsetMs + ' ms';
    byId('picture-video-delay').textContent = -controls.audioOffsetMs + ' ms';
    const menu = JSON.stringify(filter.choices);
    if (menu !== filterList) {
      filterList = menu;
      pictureFilter.replaceChildren(...Object.entries(filter.choices).map(([key,label]) => new Option(label, key)));
    }
    if (!busy && document.activeElement !== pictureFilter) pictureFilter.value = filter.preset;
    byId('picture-threshold-row').hidden = filter.preset !== 'threshold';
    if (!busy && document.activeElement !== threshold) {
      threshold.value = String(filter.threshold);
      byId('picture-threshold-value').textContent = threshold.value + '%';
    }
    const key = filter.preset + '/' + filter.threshold;
    if (key !== transformKey && globalThis.MarianaVideo) {
      globalThis.MarianaVideo.setFilterDefinition(byId('picture-transform'), filter.spec, filter.threshold);
      video.style.filter = filter.preset === 'off' ? '' : 'url(#picture-transform)';
      transformKey = key;
    }
  }
  function suspendPicture(video) {
    playAttempt = null;
    video.pause(); video.hidden = true; showCue('');
    if (pictureOptions) pictureOptions.hidden = true;
  }
  function dropPicture() {
    if (picturePanel && document.fullscreenElement === picturePanel) void document.exitFullscreen().catch(() => {});
    showCue('');
    framePicture(true);
    pictureRevision = null;
    playAttempt = trackList = filterList = transformKey = null;
    if (pictureOptions) {
      pictureOptions.hidden = true; pictureOptions.open = false;
      trackSelect?.replaceChildren();
      if (byId('picture-track-info')) byId('picture-track-info').textContent = '';
    }
    pictureGeneration++;
    pictureTask?.abort(); pictureTask = null;
    const video = byId('controller-picture');
    if (video) video.hidden = true;
    if (video?.style) video.style.filter = '';
    if (video?.hasAttribute('src')) {
      video.pause(); video.removeAttribute('src'); video.load();
    }
    if (pictureURL) URL.revokeObjectURL(pictureURL);
    pictureURL = pictureKey = retriedPicture = null;
    if (byId('picture-output')) byId('picture-output').hidden = true;
  }
  function resetStudio() {
    studioCleanup?.(); studioCleanup = null;
    dropPicture();
  }
  async function followPicture(auth) {
    const video = byId('controller-picture'), note = byId('picture-status');
    if (pictureTask) {
      if (performance.now() < pictureDeadline) return;
      pictureTask.abort();
      suspendPicture(video);
      note.textContent = 'Refreshing the video window…';
    }
    // Retry a stalled browser transfer at the next state poll. An old fetch can
    // resolve even after abort, so it must never clear or draw over its successor.
    const generation = pictureGeneration;
    const task = pictureTask = new AbortController();
    pictureDeadline = performance.now() + 30000;
    const {signal} = task;
    const valid = () => !signal.aborted && generation === pictureGeneration && token === auth && !revoking;
    try {
      let sent = performance.now();
      let data = await api('video-window', auth, {}, signal);
      if (!valid()) return;
      function ready(sample) {
        if (sample.state === 'off') { dropPicture(); return false; }
        byId('picture-output').hidden = false;
        if (sample.state === 'ready') return true;
        suspendPicture(video);
        note.textContent = sample.state === 'preparing' ? 'Preparing video…' : 'Video unavailable for this item.';
        return false;
      }
      if (!ready(data)) return;
      // A browser decoder failure is sticky for the current blob. Reacquire
      // the same ticket once, without resubmitting a playback command.
      if (retriedPicture !== data.ticket) retriedPicture = null;
      const failed = pictureKey === data.ticket && Boolean(video.error);
      if (failed && retriedPicture === data.ticket) {
        suspendPicture(video);
        note.textContent = 'Video decoding failed. Reopen video or try another recording.';
        return;
      }
      const newWindow = pictureKey !== data.ticket || failed;
      if (newWindow) {
        suspendPicture(video);
        note.textContent = 'Synchronizing with host…';
        const ticket = data.ticket;
        const blob = await api('video-window',auth,{ticket},signal);
        if (!valid()) return;
        if (blob.type !== 'video/mp4' || blob.size === 0) throw Error('Unexpected picture format');
        // A seek or pause can land during the download. Recheck before showing any frame.
        sent = performance.now();
        data = await api('video-window',auth,{},signal);
        if (!valid() || !ready(data) || data.ticket !== ticket) return;
        const replacement = URL.createObjectURL(blob);
        if (failed) retriedPicture = ticket;
        if (pictureURL) URL.revokeObjectURL(pictureURL);
        pictureKey=data.ticket; pictureURL=replacement;
        video.muted=true; video.src=pictureURL;
      }
      updatePictureControls(data.controls, video);
      showCue(data.caption);
      video.hidden=false;
      const clock = globalThis.MarianaPairedFlow.pictureClock(data, video.currentTime, (performance.now() - sent) / 1000);
      if (!data.playing) { playAttempt = null; video.pause(); }
      if (newWindow || clock.seek) video.currentTime = clock.seconds;
      video.playbackRate = clock.rate;
      note.textContent='Sound plays on the host.';
      if (data.playing && video.paused && !playAttempt) {
        // A background tab can defer play() indefinitely. Keep polling for seeks, pauses and revocation.
        const attempt = playAttempt = Promise.resolve(video.play());
        void attempt.catch(() => {
          if (playAttempt !== attempt || !valid()) return;
          suspendPicture(video);
          note.textContent = 'Picture playback is unavailable. Check browser playback settings.';
        }).finally(() => { if (playAttempt === attempt) playAttempt = null; });
      }
    } catch {
      if (valid()) {
        dropPicture();
        byId('picture-output').hidden = false;
        note.textContent='Picture unavailable. Reopen for the current track.';
      }
    } finally { if (pictureTask === task) pictureTask=null; }
  }
  let lastServiceRevision;
  function updateStudio(result, auth) {
    if (result.serviceRevision !== lastServiceRevision) {
      lastServiceRevision = result.serviceRevision;
      if (result.studio) studioCleanup?.servicesChanged?.();
    }
    if (!result.studio) { studioCleanup?.(); studioCleanup = null; }
    if (result.studio && !studioCleanup && globalThis.MarianaStudioDesk && byId('native-studio-desk')) {
      studioCleanup = globalThis.MarianaStudioDesk(byId('native-studio-desk'),
        kind => api('studio-'+kind,auth), command => {
          if (busy || !token || token!==auth || revoking) throw Error('Busy');
          return send(command,true);
        },true, name => {
          if (!token || token!==auth || revoking || !/^[a-z][a-z-]{0,31}$/.test(name)) throw Error('Unavailable');
          return api('studio/v1/'+name,auth);
        });
    }
    if (result.picture && !document.hidden) {
      // Two browser opens can land between state polls, even for the same recording.
      if (pictureRevision != null && result.pictureRevision !== pictureRevision) dropPicture();
      pictureRevision = result.pictureRevision;
      void followPicture(auth);
    } else if (pictureTask || pictureURL || !byId('picture-output')?.hidden) dropPicture();
  }
  if(byId('picture-open')) byId('picture-open').onclick=()=>send('video open',true);
  if(byId('picture-close')) byId('picture-close').onclick=()=>send('video close',true);
  // A background tab may suspend polls and playback promises. Retire the
  // old blob and captions now. Only a fresh authenticated poll may reopen it.
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) dropPicture();
  });
  window.addEventListener('pagehide',resetStudio);
  let pollVersion = 0, submitting = false, expectedId = null, pendingControl = null;
  let stateRetries = 0, resumeState = null;
  window.addEventListener('online', () => resumeState?.());
  window.addEventListener('pagehide', () => { resumeState = null; });
  async function poll() {
    const version = pollVersion, policy = policyVersion, auth = token;
    try {
      const result = await api('state', auth, lyricView?.opened() ? {lyrics:true} : {});
      if (!token || token !== auth) return;
      if (publicLink && result.renew) {
        // A new document drops all private panels, object URLs, buffers and command history.
        const mode = document.body.dataset.mode === 'console' ? 'console' : 'flow';
        finish('Access changed. Refreshing your session…');
        location.replace('/?view=' + mode + '&public=1&resume=' + Date.now() + '#pair=' + result.renew);
        return;
      }
      if (stateRetries) {
        stateRetries = 0;
        byId('native-controls').inert = false;
        note.textContent = '';
        byId('picture-output').hidden = true;
        byId('picture-status').textContent = '';
      }
      if (version === pollVersion) draw(result);
      if (policy === policyVersion && !revoking) {
        drawSession(result.session);
        if (version === pollVersion) updateStudio(result, auth);
        if (version === pollVersion && (!busy || result.lyrics)) lyricView?.update(result.lyrics, result.playback);
      }
      receiveBrowserAction(result.browserAction, auth);
      timer = setTimeout(poll, busy ? 220 : 450);
    } catch (error) {
      if (!token || token !== auth) return;
      // Drop stale frames immediately. Reopen only from an authenticated state
      // poll, including when the host closed or replaced the video in between.
      if (error instanceof StateNetworkError && !revoking && stateRetries < 2) {
        // Retry only this read. Freeze controls until the host confirms access.
        byId('native-controls').inert = true;
        note.textContent = 'Reconnecting to Mariana…';
        if (pictureRevision != null) {
          dropPicture();
          byId('picture-output').hidden = false;
          byId('picture-status').textContent = 'Reconnecting video to host…';
        }
        const delay = 500 * ++stateRetries;
        // Either signal may win. A late timer must never start another poll loop.
        const retry = () => {
          if (resumeState !== retry) return;
          resumeState = null;
          clearTimeout(timer);
          if (auth === token) return poll();
        };
        resumeState = retry;
        timer = setTimeout(retry, delay);
        return;
      }
      finish('Connection ended. Run web session in Mariana to reconnect. ' + error.message);
    }
  }
  async function submitJob(endpoint, payload) {
    if (stateRetries) throw Error('Wait for Mariana to reconnect.');
    if (!token || busy) throw Error('Wait for the current request to finish.');
    const auth = token;
    lock(true); pollVersion++; submitting = true;
    try {
      const acknowledgement = await api(endpoint, auth, payload);
      if (token !== auth) throw Error('The connection ended.');
      expectedId = acknowledgement.id;
      showPending('Sent to Mariana.');
      return expectedId;
    } catch (error) { lock(false); throw error; }
    finally { submitting = false; }
  }
  async function send(command, remember=false, libraryKey, collectionAction, typed=false) {
    if (!token || busy || !command.trim()) return;
    try {
      await submitJob('command', {command, libraryKey, collectionAction, remember:typed && historyAllowed});
      if (remember && tabRecall) assist.remember(command);
      if (editor.value.trim() === command) editor.value = '';
      if (/^(?:lyrics|lyr)(?: (?:current|search|pick)\b|$)/i.test(command) && capabilities.library && allowed('library'))
        lyricView?.toggle(true);
    } catch (error) { showPending(error.message); }
  }
  async function sendControl(payload) {
    const id = await submitJob('control', payload);
    return new Promise((resolve,reject) => { pendingControl = {id,resolve,reject}; });
  }
  const editor = byId('native-text');
  for (const tool of document.querySelectorAll('[data-native-draft]')) {
    tool.onclick = () => {
      showPanel('commands');
      editor.value = tool.dataset.nativeDraft;
      const hole = editor.value.indexOf('""');
      if (hole >= 0) editor.setSelectionRange(hole+1,hole+1);
      editor.dispatchEvent(new Event('input', {bubbles:true}));
      editor.focus();
    };
  }
  const assist = window.MarianaCommandInput.mount({
    input: editor, list: byId('native-suggestions'), status: byId('native-assist-status'), historyButton: byId('native-history'),
    suggest: async request => token && !busy ? (await api('assist', token, request)).suggestions : [],
  });
  byId('native-command').onsubmit = async event => {
    event.preventDefault();
    const line = editor.value, auth = token;
    if (!auth || busy) return;
    if (/^recall(?:\s|$)/i.test(line.trim())) {
      assist.dismiss(); editor.value='';
      await pairedHistory(line.trim().slice(6).trim().toLowerCase() || 'status');
      return;
    }
    if (explore?.command(line.trim())) {
      assist.dismiss();
      if (tabRecall) assist.remember(line);
      editor.value = '';
      if (document.body.dataset.mode === 'flow') showPanel('discover');
      else byId('catalogue-console').open = true;
      return;
    }
    const query = globalThis.MarianaLibraryView.findQuery(line);
    if (query !== null && capabilities.library) {
      assist.dismiss();
      if (tabRecall) assist.remember(line);
      editor.value = '';
      setView('flow');
      showPanel('library', true);
      libraryView.search(query, true);
      byId('native-library-query').focus();
      return;
    }
    if (await assist.review()) return;
    if (auth === token && line === editor.value) await send(line.trim(), true, undefined, undefined, true);
  };
  const service = byId('paired-service');
  if (service) {
    service.onchange = () => { byId('paired-finish').hidden = service.value !== 'lastfm'; };
    service.onchange();
    byId('paired-connect').onclick = () => send('accounts connect ' + service.value);
    byId('paired-finish').onclick = () => send('accounts finish lastfm');
    byId('paired-list').onclick = () => send('accounts list');
    byId('paired-cancel').onclick = () => send('accounts cancel ' + service.value);
  }
  for (const btn of byId('native-transport').querySelectorAll('button')) btn.onclick = () => {
    if (btn.id === 'native-play-pause' && btn.dataset.startQueue === 'true') {
      void send('queue jump 1');
      return;
    }
    if (!flow?.transport(btn.dataset.command)) void send(btn.dataset.command);
  };
  setView(new URLSearchParams(location.search).get('view') === 'flow' ? 'flow' : 'console');
  let catalogOffset = 0;
  function suggest() {
    const query = byId('native-find').value.trim().toLowerCase();
    const category = byId('native-category').value;
    const results = byId('native-matches');
    const matching = catalog.filter(item => (!category || item.category === category) && item.keywords.includes(query));
    const entries = matching.slice(catalogOffset, catalogOffset+32);
    results.replaceChildren();
    for (const entry of entries) {
      const button = document.createElement('button');
      button.type = 'button'; button.textContent = entry.name; button.title = entry.summary;
      button.onclick = () => { editor.value = entry.name + ' '; editor.focus(); };
      results.append(button);
    }
    byId('native-catalog-count').textContent = matching.length
      ? (catalogOffset+1) + '–' + (catalogOffset+entries.length) + ' of ' + matching.length + ' command forms'
      : 'No matching commands.';
    byId('native-catalog-pages').hidden = matching.length <= 32;
    byId('native-catalog-prev').disabled = catalogOffset <= 0;
    byId('native-catalog-next').disabled = catalogOffset+32 >= matching.length;
  }
  globalThis.MarianaListeningHistory?.mount(byId('paired-listening-history'),
    (mode,offset) => api('history', token, {mode,offset}),
    key => submitJob('command', {command:'history play ' + key}), true);
  const nativeLibrary = byId('native-library'), libraryQuery = byId('native-library-query');
  byId('native-command-card').after(nativeLibrary);
  const libraryView = globalThis.MarianaLibraryView.mount({
    input:libraryQuery, list:byId('native-library-results'),
    status:byId('native-library-count'), more:byId('native-library-next'),
    load:(query,offset) => api('library',token,{query,offset}),
    actions(row) {
      const actions = [
        {label:'Play',disabled:busy,run:() => void send('play ' + row.number, true, row.key)},
        {label:'Queue',disabled:busy,run:() => void send('queue add ' + row.number, true, row.key)},
      ];
      if (capabilities.similarity) actions.push({
        label:'Similar',disabled:busy,run:() => showPanel('similar',true,{number:row.number,key:row.key,title:row.title}),
      });
      return actions;
    },
  });
  byId('native-library-form').onsubmit = event => { event.preventDefault(); libraryView.search(libraryQuery.value, true); };
  editor.addEventListener('input', () => {
    if (!token || !capabilities.library) return;
    const query = globalThis.MarianaLibraryView.findQuery(editor.value);
    if (query === null || !/\s/.test(editor.value.trimStart())) {
      if (libraryPreview) {
        libraryPreview = false;
        nativeLibrary.hidden = panel !== 'library';
        libraryView.clear();
      }
      return;
    }
    if (document.body.dataset.mode !== 'flow') setView('flow');
    showPanel('commands');
    libraryPreview = true;
    nativeLibrary.hidden = false;
    editor.focus({preventScroll:true});
    libraryView.search(query);
  });
  document.addEventListener('keydown', event => {
    if (!token || editor.disabled || !globalThis.MarianaLibraryView.commandShortcut(event)) return;
    event.preventDefault();
    if (document.body.dataset.mode === 'flow') showPanel('commands');
    editor.focus();
  });
  for (const input of [byId('native-find'),byId('native-category')])
    input.oninput = () => { catalogOffset = 0; suggest(); };
  byId('native-catalog-prev').onclick = () => { catalogOffset = Math.max(0,catalogOffset-32); suggest(); };
  byId('native-catalog-next').onclick = () => { catalogOffset += 32; suggest(); };
  const connect = byId('pair');
  connect.onclick = async () => {
    if (!invitation || connect.disabled) return;
    connect.disabled = true;
    pairStatus.textContent = 'Connecting to the Mariana terminal…';
    try {
      let result;
      if (publicLink) {
        if (resuming) {
          result = await api('pair', invitation, {waiting:true});
        } else {
          const name = byId('public-device').value.trim() || 'Browser';
          if (!/^[A-Za-z0-9][A-Za-z0-9 ._-]{0,23}$/.test(name)) {
            pairStatus.textContent = 'Use letters, digits, spaces, dots, dashes or underscores.';
            connect.disabled = false;
            return;
          }
          const pending = await api('pair', invitation, {name});
          byId('public-code').textContent = pending.code;
          connect.hidden = byId('public-name').hidden = true;
          byId('public-code').hidden = false;
          pairStatus.textContent = 'Device ' + pending.device + ' · Show the host this code. Waiting for approval…';
          do {
            await new Promise(resolve => setTimeout(resolve, 1250));
            result = await api('pair', pending.ticket, {waiting:true});
          } while (result.pending);
        }
        if (!result.token || !Array.isArray(result.rights)) throw Error('Request a new invitation.');
        byId('paired-accounts').hidden = true;
        for (const button of document.querySelectorAll('[data-requires]')) {
          button.hidden = !button.dataset.requires.split(' ').every(right => result.rights.includes(right));
        }
        byId('picture-open').hidden = !result.rights.includes('video');
        byId('studio-capture').hidden = byId('compact-capture').hidden = !result.rights.includes('clips');
      } else {
        result = await api('pair', invitation, {library:byId('share-native-library').checked});
      }
      token = result.token;
      for (const entry of result.catalog) {
        const names = new Set([entry.canonical, ...(entry.forms || []).filter(f=>f.tokens.length).map(f=>[entry.canonical,...f.tokens].join(' '))]);
        for (const name of names) catalog.push({name,summary:entry.summary,category:entry.category,
          keywords:[name,entry.summary,entry.category,...entry.aliases].join(' ').toLowerCase()});
      }
      for (const category of [...new Set(catalog.map(entry => entry.category))].sort())
        byId('native-category').add(new Option(category,category));
      suggest();
      byId('pairing').hidden = true; byId('native-controls').hidden = false; note.textContent = '';
      capabilities = result;
      flow?.setEnabled(result.controls === true, result.library === true, result.rights);
      showPanel(panelAvailable('home') ? 'home' : 'commands',true);
      drawSession(result.session);
      window.scrollTo?.(0,0);
      consoleView?.focus();
      await poll();
    } catch (error) { finish('Could not connect. Run web session again. ' + error.message); }
  };
  pairStatus.textContent = invitation ? '' : 'Open the private invitation printed by web session in Mariana.';
  connect.disabled = !invitation;
  if (publicLink) {
    byId('share-native-library').closest('label').hidden = true;
    byId('public-name').hidden = resuming;
    byId('pairing').querySelector('.pair-copy > p').textContent =
      'The host chooses what this device can access. Audio stays on the host. Tunnelmole relays this connection.';
    connect.textContent = 'Request access';
    if (invitation && resuming) void connect.onclick();
  }
  revoke.onclick = async () => {
    if (!token || revoking) return;
    const auth = token;
    policyVersion++;
    revoking = true;
    allowHistory(false);
    lyricView?.allow(false);
    resetStudio(); revoke.disabled = true;
    try {
      const result = await api('revoke', auth);
      if (token === auth) {
        drawSession(result.session);
        byId('disconnect').focus();
        note.textContent = 'Terminal review is active again.';
      }
    } catch (error) {
      if (token === auth) note.textContent = error.message;
    } finally {
      revoking = false;
      revoke.disabled = false;
    }
  };
  byId('disconnect').onclick = async () => {
    const auth = token;
    finish('Disconnected. You can continue in Mariana.');
    try { await api('close', auth); }
    catch { note.textContent = 'Tab disconnected. Return to Mariana with Ctrl+C if its connection is still open.'; }
  };
  globalThis.addEventListener?.('pagehide', () => {
    if (token) void api('close', token).catch(() => {});
  });
})();
