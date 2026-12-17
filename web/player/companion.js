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
  history.replaceState(null, '', location.pathname + location.search);
  const output = byId('native-log'), note = byId('native-message'), pending = byId('native-pending');
  const catalog = [];
  let token, timer, lastJob, busy = false;
  let browserAction, policyVersion = 0, revoking = false;
  const approval = byId('native-approval'), sessionTime = byId('native-session-time');
  const browserNotice = byId('native-browser-notice'), revoke = byId('native-revoke');
  const commands = [...document.querySelectorAll('#native-transport button, #paired-accounts button'), ...byId('native-command').querySelectorAll('input,button')];
  const lyricView = globalThis.MarianaListeningLyrics?.mount({paired:true});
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
  const collectionPanels = new Set(['queue','playlists','albums','favorites','live']);
  const nav = [...byId('native-flow-nav').querySelectorAll('button[data-panel]')];
  const switches = [...document.querySelectorAll('.top nav button[data-mode]')];
  let panel = 'commands', capabilities = {}, collectionTimer = null, libraryPreview = false;
  function panelAvailable(key) {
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
    showPanel(panel,true);
  }
  for (const btn of switches) btn.onclick = () => setView(btn.dataset.mode);
  for (const btn of nav) btn.onclick = () => {
    showPanel(btn.dataset.panel);
    if (window.matchMedia('(max-width: 52rem)').matches) {
      byId(btn.getAttribute('aria-controls'))?.scrollIntoView({block:'start'});
    }
  };
  byId('native-find-similar').onclick = () => {
    if (shownMedia.occurrence) showPanel('similar',true,{occurrence:shownMedia.occurrence,title:shownMedia.title});
  };
  function finish(message) {
    lyricView?.allow(false);
    historyAllowed=false; historyRequest++;
    assist.forget();
    terminalRevision = 0; terminalErrorId = null;
    showError('', '');
    token = undefined; clearTimeout(timer); clearInterval(collectionTimer);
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
  async function api(path, auth, data = {}, signal) {
    const response = await fetch('/api/' + path, {
      method:'POST', credentials:'omit', cache:'no-store', redirect:'error', referrerPolicy:'same-origin', keepalive:path === 'close',
      headers:{'Content-Type':'application/json', Authorization:'Bearer ' + auth}, body:JSON.stringify(data), signal,
    });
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
    collections?.setBusy(locked); flow?.setBusy(locked); home?.setBusy?.(locked); similar?.setBusy?.(locked);
    for (const control of byId('native-library-results').querySelectorAll('button')) control.disabled = locked;
    byId('native-find-similar').disabled = locked || byId('native-find-similar').hidden;
  }
  let historyAllowed=false, historyRequest=0;
  async function pairedHistory(action, quiet=false) {
    const auth=token, id=++historyRequest;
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
    if (approval.textContent !== status) approval.textContent = status;
    sessionTime.textContent = Number.isFinite(state?.expirySeconds) ? 'Session time left ' + clock(state.expirySeconds) : '';
    revoke.hidden = state?.mode !== 'session';
    allowHistory(!revoke.hidden && state.shareOutput === true && capabilities.library === true);
    lyricView?.allow(!revoke.hidden && state.shareOutput === true && capabilities.library === true);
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
  let pollVersion = 0, submitting = false, expectedId = null, pendingControl = null;
  async function poll() {
    const version = pollVersion, policy = policyVersion, auth = token;
    try {
      const result = await api('state', auth, lyricView?.opened() ? {lyrics:true} : {});
      if (!token || token !== auth) return;
      if (version === pollVersion) draw(result);
      if (policy === policyVersion && !revoking) {
        drawSession(result.session);
        if (version === pollVersion) lyricView?.update(result.lyrics, result.playback);
      }
      receiveBrowserAction(result.browserAction, auth);
      timer = setTimeout(poll, busy ? 220 : 450);
    } catch (error) {
      if (token) finish('Connection ended. Run web session in Mariana to reconnect. ' + error.message);
    }
  }
  async function submitJob(endpoint, payload) {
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
      if (remember) assist.remember(command);
      if (editor.value.trim() === command) editor.value = '';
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
    const query = globalThis.MarianaLibraryView.findQuery(line);
    if (query !== null && capabilities.library) {
      assist.dismiss();
      assist.remember(line);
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
  byId('pair').disabled = !invitation;
  if (!invitation) note.textContent = 'Run web session at the Mariana prompt and open its private invitation.';
  byId('pair').onclick = async () => {
    byId('pair').disabled = true;
    try {
      const result = await api('pair', invitation, {library:byId('share-native-library').checked});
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
      flow?.setEnabled(result.controls === true, result.library === true);
      showPanel(panelAvailable('home') ? 'home' : 'commands',true);
      drawSession(result.session);
      consoleView?.focus();
      await poll();
    } catch (error) { finish('Could not connect. Run web session again. ' + error.message); }
  };
  revoke.onclick = async () => {
    if (!token || revoking) return;
    const auth = token;
    policyVersion++;
    revoking = true;
    allowHistory(false);
    lyricView?.allow(false);
    revoke.disabled = true;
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
