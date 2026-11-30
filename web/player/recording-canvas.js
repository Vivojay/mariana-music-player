(() => {
  'use strict';
  const maxBytes = 8 * 1024 * 1024;
  const maxSeconds = 12;
  const storageKey = id => 'recording-canvas/v1/' + id;
  const valid = blob => blob instanceof Blob && blob.size > 0 && blob.size <= maxBytes &&
    ['video/mp4', 'video/webm'].includes(blob.type.toLowerCase());

  async function inspect(file) {
    if (!valid(file)) throw Error('Choose a local MP4 or WebM video up to 8 MiB.');
    const probe = document.createElement('video');
    probe.preload = 'metadata';
    probe.muted = true;
    const url = URL.createObjectURL(file);
    let timeout;
    try {
      await new Promise((resolve, reject) => {
        const fail = () => reject(Error('The browser could not read this canvas video.'));
        probe.onerror = fail;
        probe.onloadedmetadata = resolve;
        timeout = setTimeout(fail, 6000);
        probe.src = url;
      });
      if (!(probe.duration > 0 && probe.duration <= maxSeconds && probe.videoWidth > 0 && probe.videoHeight > 0 &&
            Math.max(probe.videoWidth, probe.videoHeight) <= 1920 && Math.min(probe.videoWidth, probe.videoHeight) <= 1080)) {
        throw Error('Choose a video up to 12 seconds and 1920 × 1080 pixels (either orientation).');
      }
    } finally {
      clearTimeout(timeout);
      probe.onerror = probe.onloadedmetadata = null;
      probe.removeAttribute('src');
      probe.load();
      URL.revokeObjectURL(url);
    }
  }

  function mount(el, store, playing) {
    const video = el('recording-canvas'), fileInput = el('canvas-file'), clear = el('canvas-clear');
    const notice = el('canvas-status'), disc = el('fallback-cover');
    const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
    let id = null, revision = 0, chooserRevision = null, url = '', hasCanvas = false, busy = false;
    function controls() {
      fileInput.disabled = !id || busy;
      clear.disabled = !id || !hasCanvas || busy;
    }
    function hide() {
      video.hidden = true;
      disc.hidden = false;
      video.pause();
    }
    function release() {
      hide();
      if (!url) return;
      const previous = url;
      url = '';
      video.removeAttribute('src');
      video.load();
      URL.revokeObjectURL(previous);
    }
    function sync() {
      if (!url || motion.matches || !playing() || document.hidden) {
        hide();
        return;
      }
      const expected = url;
      video.muted = true;
      video.play().then(() => {
        if (url === expected && !video.paused && !motion.matches && !document.hidden && playing()) {
          video.hidden = false;
          disc.hidden = true;
        }
      }).catch(() => { if (url === expected) hide(); });
    }
    function apply(blob) {
      release();
      hasCanvas = valid(blob);
      if (hasCanvas) {
        url = URL.createObjectURL(blob);
        video.src = url;
        sync();
      }
      controls();
    }
    async function select(item) {
      const seq = ++revision;
      id = typeof item?.id === 'string' && item.id.length > 0 && item.id.length <= 256 && !item.tabOnly ? item.id : null;
      busy = false;
      hasCanvas = false;
      release();
      controls();
      notice.textContent = '';
      if (!id) return;
      try {
        const blob = await store('get', storageKey(id));
        if (seq === revision) apply(blob);
      } catch { /* Ordinary playback remains available without local storage. */ }
    }
    fileInput.addEventListener('click', () => { chooserRevision = revision; });
    fileInput.addEventListener('cancel', () => { chooserRevision = null; });
    fileInput.addEventListener('change', async () => {
      const file = fileInput.files[0], chosen = chooserRevision;
      chooserRevision = null;
      fileInput.value = '';
      if (!file || !id || busy || (chosen !== null && chosen !== revision)) return;
      const seq = ++revision, target = id;
      busy = true;
      controls();
      try {
        await inspect(file);
        if (seq !== revision) return;
        if (!await store('put', storageKey(target), file)) throw Error('Could not save this canvas to local storage.');
        if (seq !== revision) return;
        apply(file);
        notice.textContent = 'Canvas saved for this recording.';
      } catch (error) { if (seq === revision) notice.textContent = error.message; }
      finally { if (seq === revision) { busy = false; controls(); } }
    });
    clear.addEventListener('click', async () => {
      if (!id || busy) return;
      const seq = ++revision;
      busy = true;
      controls();
      try {
        if (!await store('delete', storageKey(id))) throw Error('Could not clear this canvas from local storage.');
        if (seq !== revision) return;
        apply(null);
        notice.textContent = 'Canvas cleared.';
      } catch (error) { if (seq === revision) notice.textContent = error.message; }
      finally { if (seq === revision) { busy = false; controls(); } }
    });
    video.addEventListener('error', () => {
      if (url && video.error) { release(); notice.textContent = 'This browser cannot play the saved canvas.'; }
    });
    motion.addEventListener('change', sync);
    document.addEventListener('visibilitychange', sync);
    window.addEventListener('pagehide', () => { ++revision; release(); });
    window.addEventListener('pageshow', e => { if (e.persisted && id) void select({id}); });
    return {select, sync, suspend: hide, forget: itemId => store('delete', storageKey(itemId))};
  }
  window.MarianaRecordingCanvas = {mount};
})();
