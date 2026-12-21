/* Browser adapters render the same Home typography, tiles and hierarchy as Electron. */
(() => {
  'use strict';
  const order = ['following-news', 'on-tour', 'culture', 'publisher-editions', 'pitchfork-news', 'releases', 'artist-spotlight', 'local'];
  let nextPreviewId = 0;
  function make(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }
  function button(text, click) {
    const node = make('button', '', text); node.type = 'button'; node.onclick = click; return node;
  }
  function publisher(item) { return (item.source || '').split(' · ', 1)[0]; }
  function index(key) { const i = order.indexOf(key); return i === -1 ? order.length : i; }
  function featured(sections) {
    const seen = new Set(), stories = [];
    for (const key of ['following-news', 'culture', 'releases', 'publisher-editions']) {
      for (const story of sections.find(section => section.key === key)?.items || []) {
        const identity = story.link || story.id;
        if (seen.has(identity)) continue;
        seen.add(identity); stories.push(story);
        if (stories.length === 3) return stories;
      }
    }
    return stories;
  }

  function mount(root, {controls, selection, frontPage = true} = {}) {
    if (!root) return null;
    let model, actions = {}, layout = 'editorial', paused = false;
    const expanded = new Set();
    try {
      const saved = localStorage.getItem('mariana.home.editorial-layout');
      if (saved === 'posters' || saved === 'quiet') layout = saved;
    } catch {}
    root.classList.add('editorial-home', 'browser-editorial');
    root.dataset.layout = layout;
    const sheet = make('div', 'editorial-sheet');
    const masthead = make('header', 'editorial-masthead');
    const art = make('div', 'editorial-masthead-art'); art.setAttribute('aria-hidden', 'true');
    const mastheadCopy = make('div', 'editorial-masthead-copy');
    const title = make('h1');
    title.setAttribute('aria-label', 'Mariana Home');
    const edition = make('div', 'edition-line');
    const date = new Date().toLocaleDateString(undefined, {day:'numeric', month:'long', year:'numeric'});
    edition.append(make('span', '', 'Music & culture'), make('time', '', date));
    title.append('Mariana', make('span', '', '.'));
    const status = make('p'); status.setAttribute('role', 'status');
    const footer = make('div', 'edition-footer'), sets = make('nav', 'edition-sets');
    sets.setAttribute('aria-label', 'Listen on Apple Music');
    globalThis.MarianaListening?.titles.forEach((name, i) => {
      sets.append(button(name, () => globalThis.MarianaListening.chart(i)));
    });
    footer.append(status, sets);
    mastheadCopy.append(edition, title, footer);
    masthead.append(art, mastheadCopy);
    const toolbar = make('div', 'editorial-toolbar');
    const searchLabel = make('label', '', 'Search Home'), layoutLabel = make('label', '', 'Layout');
    const query = make('input'); query.type = 'search'; query.maxLength = 160;
    const picker = make('select');
    for (const [key, text] of [['editorial', 'Editorial'], ['posters', 'Posters'], ['quiet', 'Quiet']]) {
      picker.append(new Option(text, key));
    }
    picker.value = layout;
    searchLabel.append(query); layoutLabel.append(picker); toolbar.append(searchLabel, layoutLabel);
    if (controls) toolbar.append(controls);
    const rows = make('div'), ticker = make('aside', 'editorial-ticker');
    ticker.setAttribute('aria-label', 'Featured update');
    if (frontPage) sheet.append(masthead);
    sheet.append(toolbar);
    if (selection) sheet.append(selection);
    sheet.append(rows); root.replaceChildren(sheet);
    if (frontPage) root.append(ticker);

    function card(item, kind, sections, sectionKey) {
      const article = make('article', 'editorial-card');
      article.dataset.card = kind;
      const symbol = item.id.startsWith('show:') ? '◈' : item.id.startsWith('release:') ? '◎' : '↗';
      const media = make('div', 'editorial-card-media'), byline = make('div', 'editorial-card-byline');
      const placeholder = make('span', 'editorial-placeholder', symbol), mark = make('span', 'editorial-mark', symbol);
      media.setAttribute('aria-hidden', 'true');
      media.append(placeholder);
      mark.setAttribute('aria-hidden', 'true');
      byline.append(mark, make('span', '', item.source));
      if (item.published) {
        const date = make('time', '', item.published.slice(0, 10));
        date.dateTime = item.published; byline.append(date);
      }
      const copy = make('div', 'editorial-card-copy');
      const heading = make('h3'), preview = make('div', 'editorial-card-preview');
      preview.id = `editorial-preview-${++nextPreviewId}`;
      function setPreview(open) {
        article.dataset.previewOpen = String(open);
        headline.setAttribute('aria-expanded', String(open));
      }
      const headline = button(item.title, () => setPreview(article.dataset.previewOpen !== 'true'));
      headline.className = 'editorial-headline';
      headline.setAttribute('aria-controls', preview.id);
      setPreview(false);
      article.addEventListener('keydown', event => {
        if (event.key !== 'Escape' || article.dataset.previewOpen !== 'true') return;
        event.stopPropagation();
        setPreview(false);
        headline.focus();
      });
      if (item.id === 'destination:grammys' && globalThis.MarianaListening) {
        const grammy = button(globalThis.MarianaListening.titles[2], () => globalThis.MarianaListening.chart(2));
        grammy.className = 'story-listen';
        copy.append(grammy);
      }
      const mediaSource = sectionKey === 'performance-links' || /^(follow:)?editorial:/.test(item.id);
      if (mediaSource && model.onlineEnabled && actions.requestMedia && globalThis.MarianaListening) {
        const listen = button('Find media', () => globalThis.MarianaListening.article(item, actions.requestMedia));
        listen.className = 'story-listen';
        listen.setAttribute('aria-label', 'Find media for ' + item.title);
        copy.append(listen);
      }
      heading.append(headline); copy.append(heading);
      preview.append(byline);
      if (item.summary) preview.append(make('p', '', item.summary));
      if (globalThis.MarianaPublisherViewer.publicUrl(item.link)) {
        const related = item.id === 'destination:pitchfork'
          ? sections.find(section => section.key === 'pitchfork-news')?.items.slice(0, 3)
          : item.id === 'destination:sxsw'
            ? sections.find(section => section.key === 'publisher-editions')?.items.filter(row => row.id === 'destination:sxsw-schedule')
            : [];
        if (related?.length) {
          const details = make('details', 'editorial-expand'), list = make('ul');
          if (item.id === 'destination:pitchfork') details.open = true;
          details.append(make('summary', '', 'Explore publisher'));
          for (const row of related) {
            const li = make('li');
            li.append(button(row.title, () => globalThis.MarianaPublisherViewer.open(row.link, row.title, row.summary)));
            list.append(li);
          }
          details.append(list); preview.append(details);
        }
        preview.append(button(item.id.startsWith('show:') ? 'Check date and tickets' : 'Open website',
          () => globalThis.MarianaPublisherViewer.open(item.link, item.title, item.summary)));
        globalThis.MarianaPublisherViewer.bind(article, item);
      }
      const select = actions.select?.(item);
      if (select) {
        select.classList.add('story-listen');
        copy.prepend(select);
      }
      article.append(media, copy, preview);
      actions.artwork?.(mark, item.logo, true);
      if (layout !== 'quiet') {
        actions.artwork?.(placeholder, item.logo, true);
        actions.artwork?.(media, item.artwork, false);
      }
      return article;
    }

    function tick(sections) {
      ticker.replaceChildren();
      const tour = sections.find(section => section.key === 'on-tour')?.items[0];
      const follow = sections.find(section => section.key === 'following-news')?.items[0];
      const story = tour || follow || sections.find(section => section.key === 'culture')?.items[0];
      // The paired masthead already displays status. A second, animated copy
      // beside playback controls makes the ticker's Pause look like audio.
      ticker.hidden = !story && root.id === 'native-home-content';
      if (ticker.hidden) return;
      const text = story ? [tour && tour.published, story.title, tour ? tour.summary : publisher(story)].filter(Boolean).join(' · ') : status.textContent;
      const label = tour ? 'On tour' : follow ? 'Following' : story ? 'Latest' : 'Home';
      const reduced = globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
      const moving = !paused && !reduced;
      ticker.dataset.moving = String(moving);
      const viewport = make('div', 'ticker-viewport'), track = make('div', 'ticker-track');
      track.append(make('span', '', text));
      if (moving) {
        const copy = make('span', '', text); copy.setAttribute('aria-hidden', 'true'); track.append(copy);
      }
      viewport.append(track); ticker.append(make('span', 'ticker-label', label), viewport);
      if (story?.link) ticker.append(button('Open', () => globalThis.MarianaPublisherViewer.open(story.link, story.title, story.summary)));
      const labelAction = paused ? 'Resume' : 'Pause';
      if (!reduced) ticker.append(button(root.id === 'native-home-content' ? labelAction + ' ticker' : labelAction, event => {
        paused = !paused; tick(sections); ticker.lastElementChild?.focus();
      }));
    }

    function draw() {
      if (!model) return;
      const sections = [...model.sections].sort((a, b) => index(a.key) - index(b.key));
      const terms = query.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
      const lead = terms.length || !frontPage ? [] : featured(sections);
      const leadLinks = new Set(lead.map(item => item.link || item.id));
      rows.replaceChildren();
      if (lead.length) {
        const front = make('section', 'editorial-lead'); front.setAttribute('aria-label', 'Front page');
        lead.forEach((item, i) => front.append(card(item, i ? 'brief' : 'lead', sections)));
        rows.append(front);
      }
      for (const section of sections) {
        const items = section.items.filter(item =>
          (!terms.length || terms.every(term => [item.title, item.summary, item.source, section.title].join(' ').toLowerCase().includes(term)))
          && (terms.length || section.key !== 'publisher-editions' || item.id !== 'destination:sxsw-schedule')
          && !leadLinks.has(item.link || item.id));
        if (!items.length && (section.items.length || terms.length || !['culture', 'on-tour', 'following-news'].includes(section.key))) continue;
        const directory = /-links$|^catalogue-/.test(section.key);
        const limit = directory ? 4 : 5;
        const group = make('section', 'editorial-section'); group.dataset.section = section.key;
        const header = make('header'); header.append(make('h2', '', section.title)); group.append(header);
        const tiles = make('div', 'editorial-cards' + (directory ? ' editorial-directory' : ''));
        const visible = terms.length || expanded.has(section.key) ? items : items.slice(0, limit);
        tiles.dataset.count = String(visible.length);
        visible.forEach((item, i) => tiles.append(card(item, directory || layout === 'quiet' || ['local','on-tour'].includes(section.key)
          ? 'compact' : i === 0 && section.key !== 'publisher-editions' ? 'hero' : 'story', sections, section.key)));
        if (visible.length) group.append(tiles);
        else group.append(make('p', '', section.key === 'on-tour' ? 'No listed dates.' : 'No further stories in this edition.'));
        if (!terms.length && items.length > limit) {
          const more = button(expanded.has(section.key) ? 'Show fewer' : 'Show all ' + items.length, () => {
            if (expanded.has(section.key)) expanded.delete(section.key);
            else expanded.add(section.key);
            redraw(); rows.querySelector('[data-section="' + section.key.replace(/[^a-z0-9-]/gi, '') + '"] button.editorial-more')?.focus();
          });
          more.className = 'editorial-more'; more.setAttribute('aria-expanded', String(expanded.has(section.key))); group.append(more);
        }
        rows.append(group);
      }
      if (terms.length && !rows.childElementCount) rows.append(make('p', '', 'No matching cards.'));
      if (frontPage) tick(sections);
    }
    function redraw() { actions.beforeDraw?.(); draw(); }
    query.addEventListener('input', redraw);
    picker.addEventListener('change', () => {
      layout = picker.value; root.dataset.layout = layout;
      try { localStorage.setItem('mariana.home.editorial-layout', layout); } catch {}
      redraw();
    });
    return {
      update(next, adapters) {
        model = next; actions = adapters || {}; status.textContent = next.status || ''; redraw();
      },
      clear() { globalThis.MarianaListening?.close(); model = null; rows.replaceChildren(); ticker.replaceChildren(); status.textContent = ''; },
      status,
      redraw,
    };
  }

  function bundled(rows) {
    const sections = new Map();
    const titles = {'publisher-editions':'From the publishers', 'culture-links':'Culture', 'press-links':'Music press and criticism',
      'festival-links':'Festivals', 'performance-links':'Performances', 'discovery-links':'Discover music', 'chart-links':'Charts', 'show-links':'Shows'};
    for (const row of Array.isArray(rows) ? rows : []) {
      const key = ['pitchfork','sxsw','sxsw-schedule'].includes(row.id) ? 'publisher-editions' : row.group;
      if (!titles[key]) continue;
      if (!sections.has(key)) sections.set(key, {key, title:titles[key], items:[]});
      sections.get(key).items.push({id:'destination:' + row.id, title:row.title, source:row.source, summary:row.summary, link:row.url});
    }
    return {sections:[...sections.values()], status:'Local edition · Connect native player for follows, concert dates and cached headlines'};
  }

  globalThis.MarianaEditorialFlow = Object.freeze({mount, bundled});
})();
