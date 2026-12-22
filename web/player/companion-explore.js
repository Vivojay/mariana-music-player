(() => {
  'use strict';
  const el = (tag, text, className) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  };
  function button(label, click, className) {
    const node = el('button', label, className);
    node.type = 'button';
    node.onclick = click;
    return node;
  }
  const byId = id => document.getElementById(id);
  function mount({request, send, current}) {
    if (!byId('catalogue-flow')) return;
    const root = el('div', undefined, 'mx'), capture = el('div', undefined, 'mx mx-capture');
    const form = el('form'), query = el('input'), source = el('select');
    const hint = el('p'), status = el('p'), response = el('p'), results = el('div');
    const ask = el('button', 'Search', 'mx-primary'), actions = el('div', undefined, 'mx-actions');
    let allowed, pages = [], generation = 0, loading = false, busy = false, lastSent;
    function mode(name) {
      const compact = name === 'console';
      byId(compact ? 'catalogue-compact' : 'catalogue-flow').append(root);
      byId(compact ? 'compact-capture' : 'studio-capture').append(capture);
    }
    mode(document.body.dataset.mode);
    hint.textContent = 'Pair with library access and enter web approve share on the host to use Discover and capture.';
    query.type = 'search';
    query.placeholder = 'Artist, album or recording';
    query.maxLength = 160;
    query.required = true;
    query.setAttribute('aria-label', 'Search artists, albums and recordings');
    source.setAttribute('aria-label', 'Search catalogue');
    for (const [id,label] of [['search','Library + MusicBrainz'],['local','Library only'],['apple','Apple Music artists']])
      source.add(new Option(label, id));
    ask.type = 'submit';
    form.append(query,source,ask);
    const now = button('Explore current artist', () => {
      const artist = current()?.artist;
      if (!artist) { status.textContent = 'Play a recording with an artist credit first.'; return; }
      query.value = artist;
      void browse({view:source.value,key:artist},true);
    });
    root.append(hint,form,now,status,results);
    for (const node of [status,response]) node.setAttribute('role','status');
    form.onsubmit = event => {
      event.preventDefault();
      if (query.value.trim()) void browse({view:source.value,key:query.value.trim()},true);
    };
    function lock(next) {
      busy = next;
      for (const node of [...root.querySelectorAll('[data-exec]'),...capture.querySelectorAll('[data-exec]')])
        node.disabled = busy;
    }
    function run(label, command, feedback = status) {
      const node = button(label, () => {
        if (!allowed || busy) return;
        lastSent = {command,feedback};
        feedback.textContent = 'Working on the host…';
        void send(command);
      });
      node.dataset.exec = 'true';
      node.disabled = busy;
      return node;
    }
    capture.append(el('h3','Capture a moment'), el('p',
      'Save to the host’s clips folder. Mark a start, then save up to the playhead. For a still, pause on a video frame.'));
    for (const [label,command] of [['Last 15 s','last'],['Last 30 s','last 30'],['Audio · 15 s','last 15 m4a'],
      ['Mark start','start'],['Save to here','save'],['Save frame','snap'],['Clear marks','clear']])
      actions.append(run(label,'clip '+command,response));
    capture.append(actions,response);
    function draw(data) {
      const {request:target,rows} = data;
      results.replaceChildren();
      const nav = el('div', undefined, 'mx-actions');
      if (pages.length > 1) nav.append(button('← Back', () => {
        if (loading) return;
        pages.pop(); draw(pages.at(-1));
      }));
      if (data.alternate) nav.append(button('Try Apple Music', () => browse(data.alternate)));
      if (data.follow) nav.append(run('Follow artist','artist follow '+data.follow));
      if (data.album) nav.append(run('Play album','album play '+data.album),run('Queue album','album queue '+data.album));
      const heading = el('div',undefined,'mx-heading');
      heading.append(el('small',data.follow ? 'ARTIST  /  DISCOGRAPHY' : data.album ? 'RECORDING  /  TRACKS' : 'DISCOVER'),
        el('h3',data.title),el('p',data.detail));
      results.append(nav,heading);
      if (data.types) {
        const types = el('div',undefined,'mx-actions');
        for (const type of ['',...data.types]) {
          const choice = button(type ? type.toUpperCase() : 'ALL', () => browse({...target,type,offset:0}));
          choice.setAttribute('aria-pressed',String((target.type || '') === type));
          types.append(choice);
        }
        results.append(types);
      }
      status.textContent = data.notice || '';
      const grid = el('div',undefined,'mx-results');
      const filters = el('div',undefined,'mx-actions');
      const groups = [...new Set(rows.map(item=>item.kind))];
      if (groups.length > 1 && ['search','local'].includes(target.view)) {
        for (const kind of ['',...groups]) {
          const item = button(kind || 'All results', () => {
            for (const child of grid.children) child.hidden = !!kind && child.dataset.kind !== kind;
            for (const child of filters.children) child.setAttribute('aria-pressed',String(child===item));
          });
          item.setAttribute('aria-pressed',String(!kind)); filters.append(item);
        }
      }
      for (const [index,item] of rows.entries()) {
        const node = el('article',undefined,'mx-item');
        node.dataset.kind = item.kind;
        const details = el('span',undefined,'mx-copy');
        details.append(el('small',(index+1)+' · '+item.kind),el('strong',item.title),el('span',item.detail));
        if (item.target) {
          const open = button('', () => browse(item.target),'mx-open');
          const art = el('span',Array.from(item.title)[0]?.toUpperCase() || '♪','mx-tile');
          art.setAttribute('aria-hidden','true');
          open.append(art,details); node.append(open);
        } else {
          const track = el('div',undefined,'mx-actions');
          for (const verb of ['play','queue']) {
            const control = run(verb === 'play' ? 'Play' : 'Queue',
              'album '+verb+' '+data.album+' --tracks '+item.number);
            control.setAttribute('aria-label',verb+' '+item.title); track.append(control);
          }
          node.append(details,track);
        }
        grid.append(node);
      }
      const foot = el('div',undefined,'mx-actions');
      if (!rows.length && data.notice) foot.append(el('p','This search is incomplete. Try another catalogue or retry later.'));
      else if (!rows.length) foot.append(el('p','Nothing here yet. Try another name, catalogue or release type.'));
      else if (data.total!=null) foot.append(el('span',data.total+' indexed · from '+(1+(target.offset || 0))));
      if (data.more) foot.append(button('Next page →', () => browse({...target,offset:data.nextOffset ?? (target.offset||0)+24})));
      results.append(filters,grid,foot);
      heading.tabIndex = -1;
      heading.focus({preventScroll:true});
      heading.scrollIntoView({block:'nearest'});
    }
    async function browse(target, reset=false) {
      if (!allowed || loading) return;
      const rev = ++generation;
      loading = ask.disabled = now.disabled = true;
      results.setAttribute('aria-busy','true');
      status.textContent = 'Looking up the catalogue…';
      try {
        const page = await request(target);
        if (rev !== generation) return;
        pages = reset ? [page] : [...pages.slice(-19),page];
        draw(page);
      } catch (error) {
        if (rev !== generation) return;
        status.textContent = error.message;
        if (target.view === 'artist') {
          const prior = pages.at(-1);
          const artist = prior?.rows?.find(row =>
            row.target?.view === 'artist' && row.target.key === target.key)?.title ||
            (prior?.follow === target.key ? prior.title : '');
          if (artist && prior?.alternate?.key !== artist)
            status.append(button('Find this artist on Apple Music', () => browse({view:'apple',key:artist})));
        }
      } finally {
        if (rev === generation) {
          loading = ask.disabled = now.disabled = false;
          results.removeAttribute('aria-busy');
        }
      }
    }
    function enable(value) {
      if (allowed === value) return;
      allowed = value;
      hint.hidden = value;
      form.hidden = now.hidden = capture.hidden = !value;
      if (!value) {
        generation++; pages=[]; lastSent=null; results.replaceChildren();
        loading = ask.disabled = now.disabled = false;
        query.value = status.textContent = response.textContent = '';
      }
    }
    enable(false);
    function command(text) {
      if (!allowed || !/^explore\s+/i.test(text)) return false;
      const entry = text.slice(8).trim(), page = pages.at(-1);
      if (/^(?:help|\?)$/i.test(entry)) return false;
      if (loading) return true;
      if (/^back$/i.test(entry)) {
        if (pages.length > 1) { pages.pop(); draw(pages.at(-1)); }
        else status.textContent = 'No previous page.';
      } else if (/^next$/i.test(entry)) {
        if (page?.more) void browse({...page.request,offset:page.nextOffset ?? (page.request.offset || 0)+24});
        else status.textContent = 'No more results.';
      } else if (/^open \d+$/i.test(entry)) {
        const choice = page?.rows[Number(entry.slice(5))-1];
        if (choice?.target) void browse(choice.target);
        else if (choice?.number) status.textContent = 'album play '+page.album+' --tracks '+choice.number;
        else status.textContent = 'Choose a displayed number.';
      } else {
        const match = entry.match(/^(search|local|apple|artist)\s+(.+)$/i);
        const view = match ? match[1].toLowerCase() : 'search';
        const key = match ? match[2] : entry;
        if (view !== 'artist') { query.value = key; source.value = view; }
        void browse({view:view === 'artist' && key.startsWith('apple:') ? 'apple-artist' : view,key},true);
      }
      return true;
    }
    return {mode,enable,lock,command,job(job) {
      if (!lastSent || lastSent.command !== job.command || !allowed) return;
      lastSent.feedback.textContent = job.output || (job.ok === false ? 'Action failed.' : 'Done.');
      lastSent = null;
    }};
  }
  globalThis.MarianaExplore = {mount};
})();
