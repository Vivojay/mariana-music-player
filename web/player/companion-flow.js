/* Live control strip for the terminal-owned player. */
(() => {
  'use strict';

  function positionAt(state, elapsedSeconds) {
    if (!Number.isFinite(state.position_seconds)) return 0;
    const rate = Number.isFinite(state.playback_rate) && state.playback_rate > 0 ? state.playback_rate : 1;
    const active = ['playing', 'crossfading'].includes(state.state);
    const elapsed = active && Number.isFinite(elapsedSeconds) ? Math.min(1.35, Math.max(0, elapsedSeconds)) * rate : 0;
    const bound = state.region?.active ? state.region.end_seconds : state.duration_seconds;
    return Math.max(0, Math.min(Number.isFinite(bound) ? bound : Infinity, state.position_seconds + elapsed));
  }

  function listenerLabel(state, age, clock) {
    const sync = state.listener_target;
    if (!Number.isFinite(sync?.delay) || !(sync.delay > 0)) return '';
    if (age > 1.35) return 'Host time stale · waiting for an update';
    const delay = sync.delay.toFixed(1);
    const active = ['playing','crossfading'].includes(state.state);
    if (sync.buffering || sync.age + age < sync.delay) return 'Tune-in · re-syncing to host';
    if (!active) return 'Host controls · Tune-in follows the host';
    const heard = Math.max(0, positionAt(state,age) - sync.delay * (state.playback_rate || 1));
    const source = sync.source==='browser' ? 'this browser' : sync.source==='measured' ? 'linked' : sync.source==='manual' ? 'manual' : 'target';
    return 'Host controls · Tune-in ≈ ' + clock(heard) + ' · ' + source + ' ' + delay + ' s behind';
  }

  // Use completed, authenticated video transfers only. A slow transfer drops
  // a tier immediately. Recover gradually, leaving room for audio and polling.
  function pictureQuality(publicLink, saveData=false) {
    let height, wins, hold;
    function reset() {
      height = publicLink || saveData ? 360 : 1080;
      wins = hold = 0;
    }
    reset();
    function slow() {
      height = height > 720 ? 720 : 360;
      wins = 0;
      hold = 3;
    }
    function received(bytes, elapsedMs, rate=1) {
      if (saveData || !Number.isFinite(bytes) || bytes < 16384 || !Number.isFinite(elapsedMs) || elapsedMs <= 0) return;
      const speed = Math.max(1, Math.min(2, Number(rate)||1));
      const mbps = 8 * bytes / elapsedMs / 1000 / speed;
      if (elapsedMs*speed > 3400 || (height===1080 && mbps < 8) || (height===720 && mbps < 3.7)) {
        slow();
        return;
      }
      if (hold) { hold--; return; }
      if (height===1080) return;
      wins = mbps >= (height===360 ? 5.5 : 12) ? wins+1 : 0;
      if (wins>=2) {
        height = height===360 ? 720 : 1080;
        wins = 0;
      }
    }
    function request(choice) {
      const manual = Number(choice);
      return [360,720,1080].includes(manual) ? {quality:manual} : {autoHeight:height};
    }
    return {reset, received, slow, request};
  }

  function pictureClock(data, currentTime, roundTripSeconds) {
    const rate = Number.isFinite(data.rate) ? Math.max(.25, Math.min(4, data.rate)) : 1;
    const latency = data.playing && Number.isFinite(roundTripSeconds) ? Math.min(.15, Math.max(0, roundTripSeconds / 2)) : 0;
    if (![data.position, data.offset].every(Number.isFinite) || data.offset < 0 ||
        (data.end != null && (!Number.isFinite(data.end) || data.end <= data.offset))) {
      throw Error('Invalid video window')
    }
    const end = Number.isFinite(data.end) ? data.end - data.offset : Infinity;
    const seconds = Math.max(0, Math.min(end, data.position - data.offset + latency * rate));
    const drift = seconds - currentTime;
    // Ignore small differences in state arrival time on the host-speaker path.
    const seek = !Number.isFinite(currentTime) || Math.abs(drift) > (data.playing ? .55 : .02);
    return {seconds, seek, rate};
  }

  function mount({byId, send, clock, streamRequest, coverRequest}) {
    const seek = byId('native-progress'), time = byId('native-clock'), name = byId('native-play-pause');
    const like = byId('native-like'), rate = byId('native-rating'), shuffle = byId('native-shuffle');
    const repeat = byId('native-repeat'), availability = byId('native-control-note');
    const volume = byId('native-volume'), mute = byId('native-mute'), speed = byId('native-speed');
    const listener = byId('native-listener-clock');
    let latest = {}, received = 0, enabled = false, locked = false, working = false;
    let dragOccurrence, target, frame, keyTimer;
    const getArt = byId('native-cover-request'), saveArt = byId('native-cover-save');
    const getAudio = byId('native-audio-request'), retryArt = byId('native-cover-retry');
    const receipt = byId('native-save-status');
    let libraryShared = false, imageRetry = 0, requestedCover;
    function showCover(url, mime, data, message) {
      saveArt.hidden = !url;
      retryArt.hidden = !data.key || !!url || !message || message.startsWith('Loading');
      if (!url) {
        saveArt.removeAttribute('href');
        return;
      }
      const stem = (data.title || 'Mariana').replace(/[^\p{L}\p{M}\p{N} _-]/gu,'').trim().slice(0,80);
      saveArt.download = (stem || 'Mariana') + '-cover.' + (mime === 'image/jpeg' ? 'jpg' : mime.slice(6));
      saveArt.href = url;
    }
    const tools = globalThis.MarianaListeningTools?.(seek, clock, streamRequest, {
      like:(start,liked,occurrence) => action(liked ? 'chapter-like' : 'chapter-unlike',start,occurrence),
      art:{load:coverRequest,trigger:byId('native-artwork'),onImage:showCover,
        transport:kind => action(kind === 'toggle' ? (playingNow() ? 'pause' : 'play') : kind),
        seek:sec => action('seek',tools?.snap(sec) ?? sec)},
    });
    function playingNow() { return ['playing','crossfading'].includes(latest.state); }
    const restart = byId('paired-replay');

    function canSeek() {
      return enabled && latest.occurrence && latest.seekable && !latest.live &&
        ['paused','playing'].includes(latest.state) && Number.isFinite(latest.duration_seconds) && latest.duration_seconds > 0;
    }
    let grants;
    const allowed = scope => !grants || grants.includes(scope);
    function refreshArtwork() {
      tools?.update({...latest,key:libraryShared ? latest.cover_key : null, imageRetry,
        allowSkip:allowed('skip'),allowPlayback:allowed('playback'), allowSeek:allowed('seek'),
        locked:!enabled || locked || working});
    }
    async function download(kind) {
      const art = kind === 'download-art';
      const target = latest.occurrence;
      if (!enabled || !target || locked || working || !libraryShared || !allowed('downloads')) return;
      const prompt = art ? 'Look up artwork on the host? This can send track details to a provider and update local cover tags.'
        : 'Download MP3 audio on the host? Continue only for media you have permission to save.';
      if (!globalThis.confirm(prompt + '\n\n' + (latest.title || 'Current recording'))) return;
      receipt.textContent = '';
      if (!await action(kind,undefined,target) || latest.occurrence !== target) return;
      if (art) requestedCover = target;
      else receipt.textContent = 'Audio queued on the host.';
      controls();
    }
    getArt.onclick = () => void download('download-art');
    getAudio.onclick = () => void download('download-audio');
    retryArt.onclick = () => { imageRetry++; refreshArtwork(); };
    const mark=globalThis.MarianaGlyph;
    function controls() {
      const downloadAllowed = enabled && libraryShared && allowed('downloads') && !!latest.occurrence;
      getArt.hidden = !downloadAllowed || !!latest.cover_key || !['unavailable','disabled','error','loading'].includes(latest.cover_state);
      getArt.textContent = latest.cover_state === 'loading' ? 'Finding artwork…' : 'Download artwork';
      getArt.disabled = locked || working || latest.cover_state === 'loading';
      getAudio.hidden = !downloadAllowed || latest.audio_downloadable !== true || !!latest.live;
      getAudio.disabled = locked || working;
      if (requestedCover && requestedCover === latest.occurrence && latest.cover_state !== 'loading') {
        receipt.textContent = latest.cover_key ? 'Artwork ready.' : 'No cover found. Try again later.';
        requestedCover = undefined;
      }
      seek.disabled = !canSeek() || locked || working;
      if (restart) restart.disabled = !enabled || !latest.seekable || latest.live || locked || working || !latest.occurrence;
      const playing = ['playing','crossfading'].includes(latest.state);
      if (name.dataset) name.dataset.glyph = playing ? 'pause' : 'play';
      const playLabel=playing?'Pause':'Play';
      if(mark)mark(name,playing?'pause':'play',playLabel);
      else name.textContent=playLabel;
      const startQueue = enabled && ['idle','failed'].includes(latest.state) && Number(latest.queue_count) > 0;
      if (name.dataset) name.dataset.startQueue = String(startQueue);
      name.title = startQueue ? 'Play from the beginning of the queue' : playLabel;
      name.disabled = locked || working || (enabled && !startQueue && (!latest.occurrence || !(playing || latest.state === 'paused')));
      like.disabled = locked || working || !enabled || !latest.occurrence || !latest.favorite?.toggle_enabled;
      rate.disabled = like.disabled;
      shuffle.disabled = locked || working || !enabled;
      repeat.disabled = shuffle.disabled;
      volume.disabled = mute.disabled = shuffle.disabled;
      speed.disabled = !canSeek() || locked || working;
      if (grants) {
        if (!allowed('volume')) volume.disabled = mute.disabled = true;
        if (!allowed('seek')) { seek.disabled = speed.disabled = true; if (restart) restart.disabled = true; }
        if (!allowed('favorites')) like.disabled = rate.disabled = true;
        if (!allowed('queue')) shuffle.disabled = repeat.disabled = true;
        if (!allowed('playback') || (startQueue && !allowed('queue'))) name.disabled = true;
        for (const button of byId('native-transport')?.querySelectorAll('button[data-command]') || []) {
          const action = button.dataset.command;
          if (action === '.prev' || action === '.next') button.disabled = locked || working || !allowed('skip');
          if (action.startsWith('seek ')) button.disabled = seek.disabled;
        }
      }
      mute.setAttribute('aria-pressed', String(Boolean(latest.muted)));
      if(mark)mark(mute,latest.muted?'muted':'sound',latest.muted?'Unmute':'Mute');
      else mute.textContent = latest.muted ? 'Unmute' : 'Mute';
      if (document.activeElement !== volume || !Number.isFinite(Number(volume.value)))
        volume.value = String(latest.volume ?? 100);
      const currentSpeed = String(latest.playback_rate || 1);
      if (![...speed.options].some(option => option.value === currentSpeed))
        speed.add(new Option(currentSpeed, currentSpeed));
      speed.value = currentSpeed;
      like.setAttribute('aria-pressed', String(Boolean(latest.favorite?.is_favorite)));
      if(mark)mark(like,'heart',latest.favorite?.is_favorite?'Unlike':'Like');
      else like.textContent = latest.favorite?.is_favorite ? '♥ Liked' : '♡ Like';
      rate.value = String(latest.favorite?.rating || 0);
      shuffle.setAttribute('aria-pressed', String(latest.queue_order === 'shuffle'));
      repeat.value = latest.queue_repeat || 'off';
    }
    function draw() {
      const age = Math.max(0, (performance.now()-received)/1000);
      if (listener) {
        const label = listenerLabel(latest,age,clock);
        if (listener.textContent !== label) listener.textContent = label;
        listener.hidden = !label;
      }
      if (!enabled && !latest.duration_seconds) return;
      const value = target ?? positionAt(latest, age);
      if (canSeek() && (dragOccurrence === undefined || target !== undefined)) seek.value = String(value);
      const start = (latest.listener_target ? 'Host ' : '') + (enabled && latest.live ? 'Live · ' : '');
      const playtime = clock(value);
      const label = start + playtime + (Number.isFinite(latest.duration_seconds) ? ' / ' + clock(latest.duration_seconds) : '');
      if (time.textContent !== label) time.textContent = label;
      if (seek.getAttribute('aria-valuetext') !== playtime) seek.setAttribute('aria-valuetext', playtime);
    }
    function animate() { draw(); if (enabled) frame = requestAnimationFrame(animate); }
    function abortDrag() {
      dragOccurrence = undefined; target = undefined; clearTimeout(keyTimer);
    }
    function update(state, sampleAge, transit) {
      if (latest.occurrence !== state.occurrence) {
        abortDrag();
        requestedCover = undefined;
        receipt.textContent = '';
        availability.textContent = '';
      }
      latest = state;
      refreshArtwork();
      // A repeated cached sample should not rewind the playhead at each poll.
      const age = Number.isFinite(sampleAge) ? Math.max(0, sampleAge + (transit || 0)) : 0;
      received = performance.now() - age * 1000;
      seek.max = String(Number.isFinite(state.duration_seconds) ? state.duration_seconds : 0);
      controls(); draw();
    }

    async function action(type, value, occurrence = latest.occurrence) {
      if (!enabled || locked || working) return false;
      const fields = ['shuffle','repeat','volume','mute'].includes(type) ? {} : {occurrence};
      working = true;
      availability.textContent = '';
      controls();
      try { await send({action:type, value, ...fields}); return true; }
      catch (error) { availability.textContent = error.message; return false; }
      finally { working = false; controls(); }
    }

    async function commit() {
      clearTimeout(keyTimer);
      if (target === undefined || dragOccurrence !== latest.occurrence) { abortDrag(); draw(); return; }
      const value = tools?.snap(target) ?? target, occurrence = dragOccurrence;
      dragOccurrence = undefined;
      if (await action('seek', value, occurrence)) setTimeout(() => tools?.refresh(), 420);
      target = undefined;
      draw();
    }

    seek.addEventListener('pointerdown', () => { if (canSeek()) dragOccurrence = latest.occurrence; });
    seek.addEventListener('input', () => {
      if (!canSeek()) return;
      if (dragOccurrence === undefined) dragOccurrence = latest.occurrence;
      target = Number(seek.value);
      draw();
    });
    seek.addEventListener('pointercancel', () => { abortDrag(); draw(); });
    seek.addEventListener('change', () => {
      if (target === undefined && canSeek()) {
        dragOccurrence = latest.occurrence;
        target = Number(seek.value);
      }
      clearTimeout(keyTimer);
      keyTimer = setTimeout(() => void commit(), 110);
    });
    like.onclick = () => void action('favorite');
    rate.onchange = () => void action('rating', Number(rate.value));
    shuffle.onclick = () => void action('shuffle', latest.queue_order !== 'shuffle');
    repeat.onchange = () => void action('repeat', repeat.value);
    volume.onchange = () => void action('volume', Number(volume.value));
    mute.onclick = () => void action('mute', !latest.muted);
    speed.onchange = () => void action('speed', Number(speed.value));
    return {
      update, watchAction:action,
      setEnabled(value, shared = false, rights) {
        grants = rights;
        enabled = value;
        libraryShared = value && shared;
        tools?.share(libraryShared);
        byId('native-player').dataset.fullControls = String(value);
        cancelAnimationFrame(frame);
        if (value) frame = requestAnimationFrame(animate);
        else abortDrag();
        controls(); draw();
      },
      setBusy(value) { locked = value; controls(); },
      transport(which) {
        if (!enabled) return false;
        if (which === 'p') void action(['playing','crossfading'].includes(latest.state) ? 'pause' : 'play');
        else if (which === '..') void action('replay');
        else if (which === '.prev' || which === '.next') void action(which === '.prev' ? 'previous' : 'next');
        else if (canSeek()) {
          const delta = which === 'seek +10s' ? 10 : -10;
          void action('seek', Math.min(latest.duration_seconds, Math.max(0, positionAt(latest, (performance.now()-received)/1000) + delta)));
        }
        return true;
      },
    };
  }

  globalThis.MarianaPairedFlow = {mount, positionAt, pictureClock, pictureQuality, listenerLabel};
})();
