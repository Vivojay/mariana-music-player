(() => {
  'use strict';

  function findQuery(line) {
    const match = /^\s*(?:find|f)(?:\s+([\s\S]*))?$/i.exec(line);
    if (!match) return null;
    const query = (match[1] || '').trim();
    return /(?:^|\s)(?:--?\w|(?:artist|title|album):)|\s+\d+$|"/i.test(query) ? null : query.slice(0, 160);
  }

  function commandShortcut(event) {
    if (!['/', 'k', 'K'].includes(event.key) || event.defaultPrevented || event.repeat || event.isComposing) return false;
    if (event.key !== '/') return (event.ctrlKey || event.metaKey) && !event.altKey;
    return !event.ctrlKey && !event.metaKey && !event.altKey
      && !event.target?.closest?.('input, textarea, select, [contenteditable]:not([contenteditable=false]), .xterm');
  }

  function mount({input, list, status, more, load, actions}) {
    let generation = 0;
    let next = 0;
    let total = 0;
    let timer;
    let busy = false;
    let available = false;
    let query = '';

    async function fetchPage() {
      if (!available || busy || (next !== 0 && next >= total)) return;
      const current = generation, offset = next;
      busy = true;
      more.disabled = true;
      list.setAttribute('aria-busy', 'true');
      try {
        const result = await load(query, offset);
        if (current !== generation) return;
        if (!result || !Array.isArray(result.rows) || !Number.isSafeInteger(result.total) ||
            result.total < 0 || result.rows.length > Math.max(0, result.total - offset) ||
            (!result.rows.length && offset < result.total)) throw Error('Library results are unavailable.');
        if (offset > 0 && (total !== result.total || !result.rows.length)) {
          reset(input.value, true);
          return;
        }
        next += result.rows.length;
        total = result.total;
        for (const row of result.rows) {
          const item = document.createElement(list.tagName === 'UL' ? 'li' : 'div');
          const label = document.createElement('div'), title = document.createElement('strong');
          const detail = document.createElement('small'), controls = document.createElement('div');
          item.className = 'library-result';
          label.className = 'library-result-identity';
          controls.className = 'library-result-actions';
          title.textContent = row.title;
          detail.textContent = row.detail;
          detail.hidden = !row.detail;
          label.append(title, detail);
          for (const action of actions(row)) {
            const button = document.createElement('button');
            button.type = 'button';
            button.textContent = action.label;
            button.setAttribute('aria-label', action.label + ' ' + row.title);
            button.disabled = Boolean(action.disabled);
            button.onclick = () => action.run(button);
            controls.append(button);
          }
          item.append(label, controls);
          list.append(item);
        }
        status.textContent = total ? next + ' of ' + total + ' recordings' :
          query ? 'No matching recordings.' : 'No local recordings yet.';
        more.textContent = 'Show more';
        more.hidden = next >= total;
      } catch (error) {
        if (current === generation) {
          status.textContent = error.message || 'Could not load recordings.';
          more.textContent = 'Retry';
          more.hidden = false;
        }
      } finally {
        if (current === generation) {
          busy = false;
          more.disabled = false;
          list.removeAttribute('aria-busy');
        }
      }
    }

    function reset(value, immediate) {
      ++generation;
      clearTimeout(timer);
      next = 0;
      total = 0;
      busy = false;
      query = value.trim().slice(0, 160);
      list.replaceChildren();
      list.scrollTop = 0;
      more.hidden = true;
      list.removeAttribute('aria-busy');
      status.textContent = available ? 'Searching library…' : '';
      if (!available) return;
      if (immediate) void fetchPage();
      else timer = setTimeout(fetchPage, 150);
    }

    const onInput = () => reset(input.value, false);
    const onScroll = () => {
      if (!more.hidden && more.textContent === 'Show more' &&
          list.scrollHeight - list.scrollTop - list.clientHeight < 120) void fetchPage();
    };
    const onMore = () => void fetchPage();
    input.addEventListener('input', onInput);
    list.addEventListener('scroll', onScroll, {passive:true});
    more.addEventListener('click', onMore);

    return {
      search(value = input.value, immediate = false) {
        available = true;
        input.value = value.slice(0, 160);
        reset(input.value, immediate);
      },
      clear() {
        available = false;
        input.value = '';
        reset('', false);
      },
      destroy() {
        available = false;
        ++generation;
        clearTimeout(timer);
        input.removeEventListener('input', onInput);
        list.removeEventListener('scroll', onScroll);
        more.removeEventListener('click', onMore);
      },
    };
  }

  globalThis.MarianaLibraryView = Object.freeze({mount, findQuery, commandShortcut});
})();

/* Render the same history browser inside each Library. */
globalThis.MarianaListeningHistory = {
  mount(host, load, play, archive = false) {
    const details = document.createElement('details');
    details.className = 'listening-history';
    const summary = document.createElement('summary');
    summary.textContent = 'Listening history';
    const nav = document.createElement('div'), list = document.createElement('ol');
    const note = document.createElement('p');
    note.setAttribute('role','status');
    let offset = 0, mode = 'history', revision = 0;
    const button = (parent, text, fn) => {
      const node = document.createElement('button');
      node.type = 'button'; node.textContent = text; node.onclick = fn; parent.append(node);
      return node;
    };
    function switchMode(value) { mode = value; offset = 0; void refresh(); }
    if (archive) {
      button(nav,'Recorded plays',() => switchMode('history'));
      button(nav,'Older play log',() => switchMode('archive'));
    }
    const pages = document.createElement('div');
    const newer = button(pages,'Newer',() => { offset = Math.max(0,offset-40); void refresh(); });
    const older = button(pages,'Older',() => { offset += 40; void refresh(); });
    button(nav,'Refresh',() => {offset=0; void refresh();});
    async function refresh() {
      const version = ++revision;
      if (!details.open) return;
      list.textContent = ''; note.textContent = 'Loading listening history…';
      newer.disabled = older.disabled = true;
      try {
        const data = await load(mode, offset);
        if (version !== revision) return;
        if (!Array.isArray(data?.rows)) throw Error(data?.error || 'Could not load listening history.');
        note.textContent = data.rows.length ? (mode === 'archive' ? 'Older play log' : 'Recorded plays') +
          ' · ' + (offset+1) + '–' + (offset+data.rows.length) : 'No recordings on this page.';
        for (const row of data.rows) {
          const item = document.createElement('li'), text = document.createElement('div');
          const title = document.createElement('strong'), detail = document.createElement('small');
          title.textContent = row.title; detail.textContent = row.detail;
          text.append(title,detail); item.append(text); list.append(item);
          if (row.playable) {
            const action = button(item,'Play',async () => {
              action.disabled = true;
              try { await play(row.key); }
              catch (err) { if(version === revision) note.textContent = err.message || 'Could not play the recording.'; }
              finally { action.disabled = false; }
            });
            action.setAttribute('aria-label','Play '+row.title);
          }
        }
        newer.disabled = offset === 0; older.disabled = !data.more;
      } catch (err) { if(version === revision) {note.textContent = err.message; newer.disabled = !offset;} }
    }
    details.ontoggle = () => {offset=0; void refresh();};
    details.append(summary,nav,note,list,pages); host.append(details);
    return {refresh, destroy(){++revision; details.ontoggle=null; details.remove();}};
  },
};
