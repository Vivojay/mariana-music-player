(() => {
  'use strict';

  function mount({root, request, submit, requestArtwork, requestMedia, openCollection, canOpenCollection}) {
    // A missing editorial bundle should only take Home out of the navigation.
    if (!root || typeof globalThis.MarianaEditorialFlow?.mount !== 'function') return null;
    let visible = false, busy = false, hostBusy = false, timer, model, modelKey, generation = 0;

    function make(tag, label, className) {
      const el = document.createElement(tag);
      if (label) el.textContent = label;
      if (className) el.className = className;
      return el;
    }

    let artworkBatch = null;
    function clearArtwork() {
      if (!artworkBatch) return;
      artworkBatch.controller.abort();
      for (const url of artworkBatch.urls) URL.revokeObjectURL(url);
      artworkBatch = null;
    }

    async function addArtwork(card, key, isLogo = false) {
      const batch = artworkBatch;
      if (!batch || typeof key !== 'string' || !/^[a-f0-9]{64}\.(jpg|png|webp)$/.test(key)) return;
      const {controller:{signal}, urls, pending} = batch;
      if (!pending.has(key)) pending.set(key, requestArtwork(key, signal).then(blob => {
        if (signal.aborted || !/^image\/(jpeg|png|webp)$/.test(blob.type) || !blob.size || blob.size > 2 * 1024 * 1024)
          return null;
        const url = URL.createObjectURL(blob);
        urls.add(url);
        return url;
      }).catch(() => null));
      const url = await pending.get(key);
      if (!url || signal.aborted || !card.isConnected) return;
      const image = make('img', '', isLogo ? 'editorial-logo-image' : 'editorial-card-photo');
      image.alt = '';
      if (isLogo) { image.width = 20; image.height = 20; }
      image.loading = 'lazy';
      image.decoding = 'async';
      image.addEventListener('error', () => image.remove(), {once:true});
      image.src = url;
      if (isLogo) card.replaceChildren(image);
      else card.prepend(image);
    }

    function action(label, command) {
      const button = make('button', label);
      button.type = 'button';
      button.dataset.homeAction = '';
      button.disabled = busy || hostBusy;
      button.addEventListener('click', () => void send(command));
      return button;
    }

    function updateButtons() {
      for (const button of root.querySelectorAll('button[data-home-action]')) {
        button.disabled = busy || hostBusy || button.dataset.homeUnavailable === 'true';
      }
    }

    async function send(command) {
      if (!visible || busy || hostBusy) return;
      busy = true;
      updateButtons();
      try {
        await submit(command);
      } finally {
        busy = false;
        updateButtons();
        void refresh(true);
      }
    }

    const commandStatus = make('p', '', 'paired-home-command-status');
    commandStatus.setAttribute('role', 'status');
    const controls = make('div', '', 'homepage-actions');
    const discovery = make('div', '', 'paired-home-selection');
    const feedback = make('div');
    feedback.append(commandStatus, discovery);
    const front = globalThis.MarianaEditorialFlow.mount(root, {controls, selection:feedback});

    const validChoiceId = value => typeof value === 'string' && value.length <= 128 &&
      /^(?:(?:release|catalogue):[A-Za-z0-9_.:-]+|local:[a-f0-9]{20}|local-summary:favorites)$/.test(value);

    const collections = new Map([
      ['local-summary:library', 'library'], ['local-summary:queue', 'queue'], ['local-summary:playlists', 'playlists'],
    ]);

    function selectCard(item) {
      const target = collections.get(item.id);
      if (target && openCollection && canOpenCollection?.(target)) {
        const button = make('button', `Open ${target}`);
        button.type = 'button';
        button.onclick = () => openCollection(target);
        return button;
      }
      if (!item.selectable || !validChoiceId(item.id)) return null;
      const label = item.kind === 'station' ? 'Listen live' :
        item.id.startsWith('catalogue:') ? 'Browse episodes' :
        item.id === 'local-summary:favorites' ? 'Open rated media' :
        item.id.startsWith('local:') ? 'Play or queue' : 'Find playable versions';
      return action(label, `home pick ${item.id}`);
    }

    function drawDiscovery() {
      discovery.replaceChildren();
      const selection = model.discovery;
      if (!selection) { delete discovery.dataset.item; return; }
      const {itemId, revision, state, title, message, page, hasMore} = selection;
      if (!validChoiceId(itemId) ||
          !Number.isSafeInteger(revision) || revision <= 0) return;
      const known = model.sections.some(section => section.items.some(item => item.id === itemId && item.selectable));
      if (!known) return;
      discovery.append(make('h3', title), make('p', message), action('Close selection', 'home cancel'));
      if (page > 0) discovery.append(action('Previous page', `home pick ${itemId} ${page}`));
      if (hasMore && Number.isSafeInteger(page) && page >= 0 && page < 7) {
        discovery.append(action('Next page', `home pick ${itemId} ${page + 2}`));
      }
      const list = make('ol', '', 'paired-home-choice-list');
      for (const row of selection.rows || []) {
        if (!Number.isSafeInteger(row.number) || row.number < 1 || row.number > 30) continue;
        const li = make('li');
        const label = make('div');
        label.append(make('strong', row.title), make('small', [row.artist, row.source].filter(Boolean).join(' · ')));
        li.append(label);
        if (state === 'tracks') li.append(action('Find versions', `home versions ${revision} ${row.number}`));
        if (state === 'choices' && row.playable) li.append(
          action('Play', `home play ${revision} ${row.number}`),
          action('Queue', `home queue ${revision} ${row.number}`)
        );
        list.append(li);
      }
      if (list.childElementCount) discovery.append(list);
      if (discovery.dataset.item !== itemId) discovery.scrollIntoView({block:'center'});
      discovery.dataset.item = itemId;
    }

    function startArtwork() {
      clearArtwork();
      if (visible && requestArtwork) artworkBatch = {controller: new AbortController(), urls: new Set(), pending: new Map()};
    }
    function draw() {
      if (!model) { front.clear(); front.status.textContent = 'Reading the native homepage…'; return; }
      const labels = {
        loading: 'Refreshing discovery', ready: 'Online discovery on', stale: 'Showing cached discoveries',
        partial: 'Some discovery sources unavailable', error: 'Online discovery unavailable', offline: 'Local and cached sources',
      };
      const stateLabel = model.onlineEnabled ? labels[model.state] : 'Online discovery off';
      const message = (model.message || '').trim();
      const repeat = !model.onlineEnabled && /^Online discovery (?:is )?off[.!]?$/i.test(message);
      const status = [stateLabel, !repeat && message !== stateLabel && message].filter(Boolean).join(' · ');
      const consent = action(model.onlineEnabled ? 'Turn online discovery off' : 'Enable online discovery',
        model.onlineEnabled ? 'home online disable' : 'home online enable');
      const update = action('Refresh news and releases', 'home refresh');
      update.dataset.homeUnavailable = String(!model.onlineEnabled || model.state === 'loading');
      update.disabled = update.disabled || update.dataset.homeUnavailable === 'true';
      controls.replaceChildren(consent, update);
      drawDiscovery();
      front.update({...model, status}, {
        requestMedia,
        beforeDraw: startArtwork,
        artwork: (node,key,isLogo) => void addArtwork(node,key,isLogo),
        select: selectCard,
      });
    }

    let requestGeneration = null;
    async function refresh(force = false) {
      clearTimeout(timer);
      if (!visible || document.hidden && !force || requestGeneration === generation) return;
      const epoch = generation;
      requestGeneration = epoch;
      try {
        const result = await request();
        if (!visible || generation !== epoch) return;
        const next = result?.homepage ?? result;
        if (!Array.isArray(next?.sections)) throw Error('Homepage unavailable');
        const key = JSON.stringify(next);
        if (!busy && key !== modelKey) {
          model = next;
          modelKey = key;
          draw();
        }
      } catch {
        if (visible && generation === epoch && !model) front.status.textContent = 'Home is temporarily unavailable.';
      } finally {
        if (requestGeneration === epoch) requestGeneration = null;
        if (visible && generation === epoch) {
          const updating = model?.state === 'loading' || ['loading', 'working'].includes(model?.discovery?.state);
          timer = setTimeout(() => void refresh(), updating ? 1200 : 5000);
        }
      }
    }

    document.addEventListener('visibilitychange', () => { if (!document.hidden) void refresh(true); });

    return {
      show() {
        if (visible) return;
        visible = true;
        draw();
        void refresh(true);
      },
      hide() {
        if (!visible) return;
        visible = false;
        generation++;
        clearTimeout(timer);
        clearArtwork();
      },
      setBusy(value) {
        if (hostBusy === value) return;
        hostBusy = value;
        updateButtons();
        if (!hostBusy) void refresh(true);
      },
      setPending(message) {
        commandStatus.textContent = message || '';
      },
      clear() {
        globalThis.MarianaListening?.close();
        commandStatus.textContent = '';
        hostBusy = false;
        model = modelKey = null;
        discovery.replaceChildren();
        controls.replaceChildren();
        draw();
      },
    };
  }

  globalThis.MarianaPairedHome = {mount};
})();
