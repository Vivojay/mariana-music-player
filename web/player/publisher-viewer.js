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
    const [, type, id] = key.split(':');
    if (/^youtube:[\w-]{11}$/.test(key))
      return ['YouTube', 'https://www.youtube-nocookie.com/embed/' + type + '?playsinline=1'];
    if (/^vimeo:\d{5,14}$/.test(key))
      return ['Vimeo', 'https://player.vimeo.com/video/' + type + '?dnt=1'];
    if (/^bandcamp:(album|track):\d{1,14}$/.test(key))
      return ['Bandcamp', 'https://bandcamp.com/EmbeddedPlayer/' + type + '=' + id + '/size=large/artwork=small/transparent=true/'];
    if (/^spotify:(album|track|playlist|episode):[a-zA-Z0-9]{22}$/.test(key))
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
  async function show(title, link, load, external) {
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
    panel.append(header, state, choices, stage);
    if (globalThis.MarianaPublisherViewer.publicUrl(link)) {
      const source = element('a', 'Open original ↗');
      source.href = link;
      source.rel = 'noopener noreferrer';
      source.target = '_blank';
      if (external) source.onclick = event => { event.preventDefault(); external(link); };
      panel.append(source);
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
      const media = await load(() => panel.open && current === panel);
      if (!panel.open || current !== panel) return;
      if (!media.length) {
        state.textContent = 'No public player found. Check the original for listening options.';
        return;
      }
      state.hidden = true;
      function play(index) {
        const [name, url] = media[index];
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
      if (media.length > 1) media.forEach(([name], i) => {
        const button = element('button', name + ' · ' + (i + 1));
        button.type = 'button';
        button.onclick = () => play(i);
        choices.append(button);
      });
      play(0);
    } catch {
      if (panel.open) state.textContent = 'The player is unavailable. Try opening the original.';
    }
  }
  function chart(index, external) {
    const [title, path] = sets[index];
    return show(title, 'https://music.apple.com/' + path,
      () => [['Apple Music', 'https://embed.music.apple.com/' + path]], external);
  }
  function article(item, request, external) {
    return show(item.title, item.link, async active => {
      for (let attempt = 0; attempt < 24 && active(); attempt++) {
        const response = await request(item.id);
        if (!response?.ok) throw Error('Unavailable');
        if (!response.pending) return (response.players || []).map(player).filter(Boolean);
        await new Promise(resolve => setTimeout(resolve, 400));
      }
      throw Error('Timed out');
    }, external);
  }
  globalThis.MarianaListening = Object.freeze({titles:sets.map(row => row[0]), chart, article, close});
})();
