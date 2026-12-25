/* Single artwork viewer shared by the desktop, paired session and standalone player.
   Only decoded local blobs or the desktop's validated artwork IPC response are used. */
(() => {
  'use strict';
  const clock = value => {
    if (!Number.isFinite(value)) return '–:––';
    const t = Math.max(0, Math.floor(value));
    return Math.floor(t/60)+':'+String(t%60).padStart(2,'0');
  };
  const playing = state => ['playing','crossfading'].includes(state);
  function renderLikes(layer, markers, duration) {
    const liked = duration > 0 ? markers.filter(m => m.liked && m.start_time >= 0 &&
      m.end_time > m.start_time && m.end_time <= duration+.001) : [];
    const key = JSON.stringify([duration, liked.map(m => [m.start_time,m.end_time])]);
    if (layer.dataset.ranges === key) return;
    layer.dataset.ranges = key;
    layer.textContent = '';
    for (const m of liked) {
      const mark = document.createElement('i');
      mark.className = 'liked-segment';
      mark.style.left = m.start_time*100/duration+'%';
      mark.style.width = (m.end_time-m.start_time)*100/duration+'%';
      layer.append(mark);
    }
  }
  function create({transport, seek, load, fetchCover, trigger, onImage}) {
    const panel = document.createElement('dialog');
    panel.className = 'art-stage';
    panel.setAttribute('aria-label','Now playing artwork');
    // All dynamic text is assigned with textContent.
    panel.innerHTML = '<img class="art-wash" alt="" hidden><div class="art-inner">'+
      '<header><strong>mariana</strong><span class="art-context"></span>'+
      '<button type="button" class="art-close" autofocus aria-label="Close artwork" title="Close (Esc)">'+
      '<svg viewBox="0 0 24 24"><path d="M5 5l14 14M5 19 19 5"/></svg></button></header>'+
      '<div class="art-main"><button type="button" class="art-frame" aria-label="Enlarge cover" aria-pressed="false">'+
      '<img class="art-print" alt="Current cover"><span class="art-zoom"><svg viewBox="0 0 24 24">'+
      '<path d="M14 4h6v6M20 4l-7 7M10 20H4v-6m0 6 7-7"/></svg></span></button>'+
      '<div class="art-empty"><p role="status"></p><button type="button">Fetch artwork</button></div></div>'+
      '<footer><div class="art-deck">'+
      '<button type="button" class="art-prev" aria-label="Previous track"><svg viewBox="0 0 24 24"><path d="m15 4-8 8 8 8"/></svg></button>'+
      '<div class="art-credit"><button type="button" class="art-toggle">'+
      '<svg class="art-pause" viewBox="0 0 24 24"><path d="M8 5v14m8-14v14"/></svg>'+
      '<svg class="art-play" viewBox="0 0 24 24"><path d="M6 3v18l14-9z"/></svg></button>'+
      '<h2></h2><p></p></div>'+
      '<button type="button" class="art-next" aria-label="Next track"><svg viewBox="0 0 24 24"><path d="m9 4 8 8-8 8"/></svg></button></div>'+
      '<div class="art-time"><time></time><div class="art-track"><div class="art-progress"></div>'+
      '<div class="art-likes"></div><input type="range" aria-label="Seek" min="0" step="0.1"></div><time></time></div>'+
      '</footer></div>';
    const q = s => panel.querySelector(s), close = q('.art-close'), frame = q('.art-frame'),
      wash = q('.art-wash'), print = q('.art-print'), empty = q('.art-empty'), fetch = q('.art-empty button'),
      range = q('input'), toggle = q('.art-toggle'), prev = q('.art-prev'), next = q('.art-next');
    let data = {}, source, revision = 0, url, previousFocus, drag, openId;
    const thumb = trigger && document.createElement('img');
    if (thumb) {
      thumb.alt = '';
      trigger.append(thumb);
      trigger.onclick = open;
    }
    function zoom(value) {
      panel.classList.toggle('art-large',value);
      frame.setAttribute('aria-pressed',String(value));
      frame.setAttribute('aria-label',value ? 'Fit cover' : 'Enlarge cover');
    }
    function display(value, message, mime) {
      if (url && url !== value && url.startsWith('blob:')) URL.revokeObjectURL(url);
      url = value;
      for (const img of [wash,print,thumb]) {
        if (!img) continue;
        img.hidden = !value;
        if (value) img.src = value;
        else img.removeAttribute('src');
      }
      if (trigger) trigger.hidden = !value;
      onImage?.(value, mime, data, message);
      frame.hidden = !value;
      empty.hidden = !!value;
      q('.art-empty p').textContent = message || '';
      fetch.hidden = !fetchCover || data.loading || Boolean(value);
    }
    async function resolve() {
      const id = ++revision;
      display(null, data.loading || data.key ? 'Loading artwork…' : data.reason || 'No artwork is available for this recording.');
      if (!data.key) return;
      try {
        const image = await load(data.key);
        if (id !== revision) return;
        if (image instanceof Blob && image.size > 0 && image.size <= 8388608 && /^image\/(png|jpeg|webp)$/.test(image.type)) {
          display(URL.createObjectURL(image), '', image.type);
        } else if (typeof image === 'string' && /^data:image\/(png|jpeg|webp);base64,/.test(image)) display(image);
        else display(null,'No cover found on this recording.');
      } catch { if (id === revision) display(null,'Artwork could not be loaded.'); }
    }
    print.onerror = () => { if (url && print.getAttribute('src') === url) display(null,'Artwork could not be displayed.'); };
    fetch.onclick = async () => {
      const id = revision;
      fetch.disabled = true;
      try {
        const result = await fetchCover(data.media_id);
        if (id === revision && !result.ok) q('.art-empty p').textContent = result.error || 'No provider cover available.';
      } catch { if (id === revision) q('.art-empty p').textContent = 'Artwork request failed.'; }
      finally { fetch.disabled = false; }
    };
    function paint() {
      const m = data, duration = m.duration_seconds;
      const pos = drag ? Number(range.value) : m.position_seconds || 0;
      q('.art-time time').textContent = clock(pos);
      q('.art-time time:last-child').textContent = clock(duration);
      q('.art-track').style.setProperty('--played', (duration ? Math.min(100,100*pos/duration) : 0)+'%');
      if (!drag) {
        range.max = String(duration || 1);
        range.value = String(pos);
      }
      range.disabled = !duration || !m.seekable || !seek || m.allowSeek === false;
      if (m.locked) range.disabled = true;
      const markers = m.chapter_markers || [];
      renderLikes(q('.art-likes'),markers,duration);
      const chapter = markers.find(c => c.start_time <= pos && c.end_time > pos);
      const name = m.title || 'Now playing';
      const split = name.split(/\s+[-–—]\s+/);
      if (m.artist && split.length > 1 && split[0].normalize().toLowerCase() === m.artist.normalize().toLowerCase()) split.shift();
      const title = chapter?.title || split.join(' — ');
      const heading = q('h2');
      heading.textContent = heading.title = title;
      q('.art-credit p').textContent = m.artist || m.source_label || m.source || '';
      const index = chapter && markers.indexOf(chapter)+1;
      q('.art-context').textContent = [
        chapter ? name : (m.source_label || m.source || 'Now playing'),
        index ? 'Chapter '+index+' / '+markers.length : m.queue_position ? m.queue_position+' / '+m.queue_count : '',
      ].filter(Boolean).join('   ·   ');
      toggle.setAttribute('aria-label',playing(m.state) ? 'Pause' : 'Play');
      toggle.classList.toggle('art-playing',playing(m.state));
      prev.disabled = next.disabled = !!m.locked || m.allowSkip === false;
      toggle.disabled = !!m.locked || m.allowPlayback === false;
      range.setAttribute('aria-valuetext',clock(pos)+(chapter ? ' '+chapter.title : ''));
    }
    let frameId, received = 0;
    function animate(now) {
      if (!panel.open) return;
      if (playing(data.state) && !drag && data.duration_seconds > 0) {
        const elapsed = Math.min(1.35, Math.max(0, now-received)/1000);
        const at = Math.min(data.duration_seconds, (data.position_seconds || 0) + elapsed*(data.playback_rate || 1));
        q('.art-track').style.setProperty('--played', (100*at/data.duration_seconds)+'%');
      }
      frameId = requestAnimationFrame(animate);
    }
    function open() {
      if (!data.media_id || panel.open) return;
      previousFocus = document.activeElement;
      openId = data.media_id;
      document.body.append(panel);
      if (!trigger) void resolve();
      paint();
      panel.showModal();
      frameId = requestAnimationFrame(animate);
    }
    function dismiss() {
      cancelAnimationFrame(frameId);
      if (panel.open) panel.close();
      panel.remove();
      drag = undefined;
      zoom(false);
      if (!trigger) { ++revision; display(null); }
      if (previousFocus?.isConnected) previousFocus.focus({preventScroll:true});
      previousFocus = null;
    }
    function update(next) {
      const identity = JSON.stringify([next.media_id,next.key,next.loading,next.reason,next.imageRetry]);
      if (next.position_seconds !== data.position_seconds || next.state !== data.state
          || next.media_id !== data.media_id) received = performance.now();
      data = next;
      if (panel.open && openId !== next.media_id) {
        drag = undefined;
        openId = next.media_id;
        zoom(false);
      }
      if (!data.media_id && panel.open) dismiss();
      if (source !== identity) {
        source = identity;
        if (panel.open || trigger) void resolve();
      }
      if (panel.open) paint();
    }
    frame.onclick = () => zoom(!panel.classList.contains('art-large'));
    close.onclick = dismiss;
    panel.oncancel = e => { e.preventDefault(); dismiss(); };
    panel.onkeydown = event => {
      event.stopPropagation();
      if (event.key === 'Escape') { event.preventDefault(); dismiss(); }
    };
    q('.art-main').onclick = e => { if (e.target === e.currentTarget) dismiss(); };
    for (const [button, action] of [[prev,'previous'],[next,'next'],[toggle,'toggle']])
      button.onclick = () => transport(action);
    range.oninput = () => { drag = data.media_id; paint(); };
    range.onpointercancel = range.onblur = () => { drag = undefined; };
    range.onchange = () => {
      if (drag && drag === data.media_id) seek(Number(range.value), range.getBoundingClientRect().width);
      drag = undefined;
    };
    return {open, update, destroy() {
      dismiss(); ++revision; display(null);
      if (trigger) { trigger.onclick = null; thumb.remove(); }
    }};
  }
  // Read only bounded, explicitly tagged pictures in local MP3 and FLAC files.
  async function localCover(file) {
    if (!(file instanceof Blob)) return null;
    const bytes = new Uint8Array(await file.slice(0, 8388608).arrayBuffer());
    const str = (p,n) => String.fromCharCode(...bytes.subarray(p,p+n));
    const number = (p,n=4,base=256) => {
      let value=0;
      for (let i=p;i<p+n;i++) {
        if (i>=bytes.length || bytes[i]>=base) throw Error('Invalid tag length');
        value=value*base+bytes[i];
      }
      return value;
    };
    const image = (start,end) => {
      if (start < 0 || end > bytes.length || end-start < 12) return null;
      const type = str(start,3)==='\xff\xd8\xff' ? 'image/jpeg'
        : str(start,8)==='\x89PNG\r\n\x1a\n' ? 'image/png'
        : str(start,4)==='RIFF' && str(start+8,4)==='WEBP' ? 'image/webp' : null;
      return type ? new Blob([bytes.subarray(start,end)],{type}) : null;
    };
    if (str(0,3)==='ID3' && [3,4].includes(bytes[3]) && !(bytes[5] & 0xc0)) {
      const limit=Math.min(10+number(6,4,128),bytes.length);
      for (let p=10;p+10<limit;) {
        const size=number(p+4,4,bytes[3]===4?128:256), end=p+10+size;
        if (!size || end>limit) break;
        if (str(p,4)==='APIC' && bytes[p+9]===0) {
          let pos=p+10;
          const encoding=bytes[pos++], width=(encoding===1 || encoding===2)?2:1;
          while (pos<end && bytes[pos]) pos++;
          pos+=2;
          while (pos+width<=end && (bytes[pos] || (width===2 && bytes[pos+1]))) pos+=width;
          const found=image(pos+width,end);
          if (found) return found;
        }
        p=end;
      }
    }
    if (str(0,4)==='fLaC') {
      for (let p=4;p+4<bytes.length;) {
        const end=p+4+number(p+1,3);
        if (end>bytes.length) break;
        if ((bytes[p]&127)===6) {
          let k=p+8;
          k+=4+number(k);
          k+=4+number(k)+16;
          const size=number(k);
          if (k+4+size===end) return image(k+4,end);
        }
        if (bytes[p]&128) break;
        p=end;
      }
    }
    return null;
  }
  globalThis.MarianaArt = {create,renderLikes,localCover};
})();
