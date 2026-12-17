/* The publisher is always a separate, sandboxed document. */
(() => {
  'use strict';
  function publicUrl(value) {
    if (typeof value !== 'string' || value.length > 2048 || /[\s\\\u0000-\u001f]/.test(value)) return null;
    try {
      const url = new URL(value);
      // Home sends catalogue links. Also reject local/test origins and numeric hosts.
      if (url.protocol !== 'https:' || url.username || url.password || url.port ||
          !/^(?:[a-z0-9-]+\.)+[a-z]{2,}$/i.test(url.hostname) ||
          /\.(?:local|localhost|internal|test|example|invalid|onion)$/i.test(url.hostname)) return null;
      return url;
    } catch { return null; }
  }

  let dialog, frame, address, heading, origin, reader, status, preview, external;
  function create(tag, text) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    return node;
  }
  function ensureViewer() {
    if (dialog) return;
    dialog = create('dialog');
    dialog.className = 'publisher-viewer';
    dialog.setAttribute('aria-label', 'Publisher website');
    const bar = create('header');
    const identity = create('div');
    heading = create('strong'); address = create('small');
    identity.append(heading, address);
    const buttons = create('div');
    buttons.className = 'publisher-viewer-actions';
    external = create('a', 'Open in browser');
    external.target = '_blank'; external.rel = 'noopener noreferrer';
    preview = create('button', 'Show preview');
    preview.type = 'button'; preview.hidden = true;
    const close = create('button', 'Close'); close.type = 'button';
    close.onclick = () => dialog.close();
    buttons.append(preview, external, close); bar.append(identity, buttons);
    status = create('p');
    frame = create('iframe');
    frame.title = 'Publisher website';
    frame.referrerPolicy = 'no-referrer';
    frame.setAttribute('sandbox', 'allow-scripts');
    frame.setAttribute('allow', "autoplay 'none'; camera 'none'; microphone 'none'; geolocation 'none'; payment 'none'");
    reader = create('section'); reader.hidden = true;
    preview.onclick = () => {
      frame.hidden = !frame.hidden;
      reader.hidden = !frame.hidden;
      preview.textContent = frame.hidden ? 'Show website' : 'Show preview';
    };
    dialog.addEventListener('close', () => {
      frame.removeAttribute('src');
      origin?.focus?.();
      origin = null;
    });
    dialog.append(bar, status, frame, reader);
    document.body.append(dialog);
  }

  function open(raw, title, summary, openExternal) {
    const url = publicUrl(raw);
    if (!url) return false;
    ensureViewer();
    if (!dialog.open) origin = document.activeElement;
    heading.textContent = title || url.hostname;
    address.textContent = url.hostname;
    external.href = url.href;
    external.onclick = openExternal ? event => { event.preventDefault(); void openExternal(url.href); } : null;
    reader.replaceChildren(create('h2', title || url.hostname), create('p', summary || 'This publisher has no cached text preview.'));
    status.textContent = 'If the site prevents embedded viewing, use the preview or open it in your browser.';
    reader.hidden = true;
    frame.hidden = false;
    preview.hidden = false;
    preview.textContent = 'Show preview';
    if (!dialog.open) dialog.showModal();
    frame.src = url.href;
    return true;
  }

  function blocked(value) {
    if (!dialog?.open || preview.hidden) return;
    const rejected = publicUrl(value);
    const requested = publicUrl(frame.src);
    if (!rejected || !requested || rejected.origin !== requested.origin || rejected.pathname !== requested.pathname) return;
    frame.hidden = true;
    frame.removeAttribute('src');
    reader.hidden = false;
    preview.hidden = true;
    status.textContent = 'This publisher blocked embedded viewing. You can read the preview or open the publisher in your browser.';
  }

  function bind(card, item, openExternal) {
    if (!publicUrl(item.link)) return;
    card.addEventListener('dblclick', event => {
      if (event.target.closest('button,a,summary,input')) return;
      open(item.link, item.title, item.summary, openExternal);
    });
  }

  globalThis.MarianaPublisherViewer = Object.freeze({open, publicUrl, bind, blocked});
})();

/* Only construct players on explicit request. No article HTML or signed media URLs reach this view. */
(() => {
  'use strict';
  const sets = [
    ['Global Top 100', 'in/playlist/top-100-global/pl.d25f5d1181894928af76c85c967f8f31'],
    ['India Top 100', 'in/playlist/top-100-india/pl.c0e98d2423e54c39b3df955c24df3cc5'],
    ['Grammy winners · 2026', 'us/playlist/grammys-2026-winners/pl.f6e1e3d4d0a54a0f8aef1d203d9dd2a3'],
  ];
  function player(key) {
    if (typeof key !== 'string') return null;
    if (/^clip:https:\/\/(?:(?:www|cdn)\.brooklynvegan\.com|(?:media\.)?pitchfork\.com|daily\.bandcamp\.com)\/[a-z0-9/_.-]+\.(mp4|webm|mp3|ogg|m4a)$/i.test(key)) {
      return [/\.(mp4|webm)$/i.test(key) ? 'Video' : 'Audio', key.slice(5)];
    }
    if (/^ytlist:(?:PL|UU|OLAK5uy_)[A-Za-z0-9_-]{10,64}$/.test(key))
      return ['YouTube playlist', 'https://www.youtube-nocookie.com/embed/videoseries?playsinline=1&list=' + key.slice(7)];
    if (/^scpath:[a-z0-9_-]{1,80}\/(?:sets\/)?[a-z0-9_-]{1,180}$/i.test(key))
      return ['SoundCloud', 'https://w.soundcloud.com/player/?url=' + encodeURIComponent('https://soundcloud.com/' + key.slice(7))];
    if (/^apple:[a-z]{2}:(?:(?:album|song):[1-9]\d{0,13}|playlist:pl\.[a-zA-Z0-9-]{6,80})$/.test(key)) {
      const [, region, kind, ref] = key.split(':');
      return ['Apple Music', 'https://embed.music.apple.com/' + region + '/' + kind + '/-/' + ref];
    }
    const [, type, id] = key.split(':');
    if (/^youtube:[\w-]{11}$/.test(key))
      return ['YouTube', 'https://www.youtube-nocookie.com/embed/' + type + '?playsinline=1'];
    if (/^vimeo:\d{5,14}$/.test(key))
      return ['Vimeo', 'https://player.vimeo.com/video/' + type + '?dnt=1'];
    if (/^bandcamp:(album|track):\d{1,14}$/.test(key))
      return ['Bandcamp', 'https://bandcamp.com/EmbeddedPlayer/' + type + '=' + id + '/size=large/artwork=small/transparent=true/'];
    if (/^spotify:(album|track|playlist|episode|show):[a-zA-Z0-9]{22}$/.test(key))
      return ['Spotify', 'https://open.spotify.com/embed/' + type + '/' + id];
    if (/^soundcloud:(tracks|playlists):\d{1,14}$/.test(key))
      return ['SoundCloud', 'https://w.soundcloud.com/player/?url=' + encodeURIComponent('https://api.soundcloud.com/' + type + '/' + id)];
    return null;
  }

  function element(tag, text) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    return node;
  }

  let current;
  function close() { current?.close(); }
  const messages = new Map(Object.entries({
    empty: 'This page has no supported public player in its markup or linked releases.',
    blocked: 'The publisher restricted access to this page. Open the original to check availability.',
    timeout: 'The publisher took too long to respond.',
    redirect: 'The page redirects outside the supported sites.',
    network: 'Mariana could not reach the publisher or the page is unavailable.',
    size: 'This page exceeded the scan size limit.',
    format: 'The publisher returned an unsupported page format.',
    partial: 'Some linked releases could not be checked.',
    parse: 'Mariana could not read this page.',
    busy: 'Other media lookups are still running.',
    stale: 'Refresh Home or check that online discovery is on.',
    limit: 'The catalog search limit was reached. Try again in a minute.',
    ambiguous: 'This headline does not identify a single artist clearly enough.',
    nomatch: 'No matching artist or recording was found in the Apple Music India catalog.',
    unsupported: 'The player format is unsupported in this version of Mariana.',
    direct: 'From the publisher',
    mixed: 'From the publisher and linked releases',
    linked: 'From linked releases or performances',
    related: 'Related music · Apple Music India · Matched by headline',
    archive: 'Archive pick · The current page did not return a player'
  }));
  async function show(title, link, load, external, alternate) {
    close();
    const panel = current = element('dialog');
    panel.className = 'listening-room';
    panel.setAttribute('aria-label', title);
    const header = element('header'), dismiss = element('button', 'Close');
    dismiss.type = 'button';
    dismiss.onclick = () => panel.close();
    header.append(element('h2', title), dismiss);
    const state = element('p', 'Looking for public players…');
    state.setAttribute('role', 'status');
    const choices = element('nav'), stage = element('div');
    choices.setAttribute('aria-label', 'Media in this feature');
    const origin = element('p'), actions = element('footer');
    origin.className = 'listening-origin';
    origin.hidden = true;
    actions.className = 'listening-actions';
    function action(text, run) {
      const button = element('button', text);
      button.type = 'button';
      button.onclick = run;
      actions.append(button);
      return button;
    }
    panel.append(header, origin, state, choices, stage, actions);
    if (alternate) {
      const button = action(alternate.text, alternate.run);
      button.title = alternate.hint;
    }
    if (globalThis.MarianaPublisherViewer.publicUrl(link)) {
      const source = element('a', 'Open original ↗');
      source.href = link;
      source.rel = 'noopener noreferrer';
      source.target = '_blank';
      if (external) source.onclick = event => { event.preventDefault(); external(link); };
      actions.append(source);
    }
    panel.addEventListener('close', () => {
      stage.querySelector('video,audio')?.pause();
      stage.replaceChildren();
      panel.remove();
      if (current === panel) current = null;
    }, {once:true});
    document.body.append(panel);
    panel.showModal();
    try {
      const result = await load(() => panel.open && current === panel, text => { state.textContent = text; });
      const media = result.media || result;
      if (!panel.open || current !== panel) return;
      if (!media.length) {
        state.textContent = messages.get(result.reason) || messages.get('empty');
        if (['network', 'timeout', 'busy', 'parse', 'partial'].includes(result.reason)) {
          const retry = action('Try again', () => show(title, link, load, external, alternate));
          retry.disabled = true;
          setTimeout(() => { retry.disabled = false; }, result.reason === 'busy' ? 1200 : 4200);
        }
        return;
      }
      state.hidden = true;
      function play(index) {
        const [name, url, label] = media[index];
        origin.textContent = [messages.get(result.reason), label].filter(Boolean).join('  ·  ');
        origin.hidden = !origin.textContent;
        state.hidden = true;
        const previous = stage.querySelector('video,audio');
        if (previous) previous.pause();
        Array.from(choices.children).forEach((button, i) => button.setAttribute('aria-pressed', String(i === index)));
        const video = name === 'Video';
        if (video || name === 'Audio') {
          const clip = element(video ? 'video' : 'audio');
          clip.controls = true;
          clip.playsInline = true;
          clip.preload = 'metadata';
          clip.src = url;
          clip.onerror = () => {
            if (stage.contains(clip)) {
              state.hidden = false;
              state.textContent = 'This clip is unavailable. Try the original.';
            }
          };
          stage.replaceChildren(clip);
          if (video) {
            const label = element('label'), loop = element('input');
            loop.type = 'checkbox';
            loop.onchange = () => { clip.loop = loop.checked; };
            label.append(loop, ' Loop video');
            stage.append(label);
          }
          return;
        }
        const frame = element('iframe');
        frame.title = name + ' · ' + title;
        frame.referrerPolicy = 'strict-origin-when-cross-origin';
        frame.setAttribute('sandbox', 'allow-scripts allow-same-origin allow-presentation');
        frame.allow = "encrypted-media; fullscreen; picture-in-picture; camera 'none'; microphone 'none'";
        frame.src = url;
        stage.replaceChildren(frame);
        if (name === 'YouTube' || name === 'Vimeo') {
          const label = element('label'), loop = element('input');
          loop.type = 'checkbox';
          loop.onchange = () => {
            const target = new URL(url);
            if (loop.checked) {
              target.searchParams.set('loop', '1');
              if (name === 'YouTube') target.searchParams.set('playlist', target.pathname.split('/').pop());
            }
            frame.src = target.href;
          };
          label.append(loop, ' Loop video (reloads player)');
          stage.append(label);
        }
      }
      if (media.length > 1) media.forEach(([name, , label], i) => {
        const button = element('button', label ? name + ' · ' + label : name + ' · ' + (i + 1));
        if (label) button.title = label;
        button.type = 'button';
        button.onclick = () => play(i);
        choices.append(button);
      });
      play(0);
    } catch {
      if (panel.open && current === panel) {
        state.textContent = 'The player could not connect. Check the session and try again.';
        action('Try again', () => show(title, link, load, external, alternate));
      }
    }
  }
  function chart(index, external) {
    const [title, path] = sets[index];
    return show(title, 'https://music.apple.com/' + path,
      () => [['Apple Music', 'https://embed.music.apple.com/' + path]], external);
  }
  function article(item, request, external, related = false) {
    const alternate = /^(?:follow:)?editorial:/.test(item.id) ? {
      text: related ? 'Back to publisher' : 'Related music · Apple Music',
      hint: related ? 'Show the original player' : 'Search Apple Music India using the public headline',
      run: () => article(item, request, external, !related)
    } : null;
    return show(item.title, item.link, async (active, update) => {
      const start = performance.now();
      while (active() && performance.now() - start < 16500) {
        update(related ? 'Searching Apple Music India…' : performance.now() - start > 2000
          ? 'Checking the page and linked players…' : 'Checking the publisher…');
        const response = await request((related ? 'related:' : '') + item.id);
        if (!response?.ok) return {media: [], reason: 'stale'};
        if (!response.pending) {
          const keys = Array.isArray(response.players) ? response.players.slice(0, 12) : [];
          const media = keys.map((key, i) => {
            const target = player(key);
            const label = response.labels?.[i];
            return target && [...target, typeof label === 'string' ? label.slice(0, 96) : ''];
          }).filter(Boolean);
          return {media, reason: keys.length && !media.length ? 'unsupported' : response.mediaStatus};
        }
        await new Promise(resolve => setTimeout(resolve, 400));
      }
      return {media: [], reason: 'timeout'};
    }, external, alternate);
  }
  globalThis.MarianaListening = Object.freeze({titles:sets.map(row => row[0]), chart, article, close});
})();
