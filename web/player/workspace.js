/* Workspace navigation and imported media. The play queue owns its own order. */
(() => {
  'use strict';
  const areas = new Set(['home', 'library', 'discover', 'studio', 'rooms', 'settings']);
  const legacy = item => !item.url && /^(Local audio|Local video)$/.test(item.by || '');

  function makeLibrary(saved, queue) {
    const rows = Array.isArray(saved.library) ? saved.library.filter(item => item?.id && item.title) : queue
      .filter(legacy).map(({id,title,by,video}) => ({
        id,title,by,video:video ?? Boolean(globalThis.MarianaVideo?.isVideo({name:title})),
      }));
    saved.library = rows;
    const view = (query = '', kind = 'all') => {
      const terms = query.toLowerCase().trim().split(/\s+/).filter(Boolean);
      return rows.map((item, i) => ({item, number:i + 1})).filter(({item}) =>
        (kind === 'all' || (kind === 'video') === Boolean(item.video)) &&
        terms.every(term => (item.title + ' ' + item.by).toLowerCase().includes(term)));
    };
    return {rows, view};
  }

  function mount({list, play, queue, remove}) {
    const byId = id => document.getElementById(id);
    const nav = byId('workspace-navigation');
    const query = byId('library-query');
    const kind = byId('library-kind');
    const view = globalThis.MarianaLibraryView.mount({
      input:query, list:byId('local-library-rows'), status:byId('library-count'), more:byId('library-later'),
      load(value, offset) {
        const matches = list(value, kind.value);
        return {total:matches.length, rows:matches.slice(offset, offset + 40).map(({item, number}) => ({
          item, title:item.title, detail:'#' + number + ' · ' + (item.video ? 'Video' : 'Audio'),
        }))};
      },
      actions:({item}) => [
        {label:'Play', run:() => void play(item)},
        {label:'Queue', run:() => void queue(item)},
        {label:'Remove', run(button) {
          if (button.dataset.confirm === 'true') { void remove(item); return; }
          button.dataset.confirm = 'true';
          button.textContent = 'Confirm';
          button.setAttribute('aria-label', 'Confirm removal of ' + item.title);
        }},
      ],
    });

    function open(area, moveFocus = false) {
      if (!areas.has(area)) return false;
      document.body.dataset.workspace = area;
      for (const button of nav.querySelectorAll('[data-area]')) {
        if (button.dataset.area === area) button.setAttribute('aria-current', 'page');
        else button.removeAttribute('aria-current');
      }
      if (moveFocus) byId('workspace-' + area)?.focus({preventScroll:true});
      if (moveFocus && document.body.dataset.mode === 'flow') window.scrollTo({top:0, behavior:'auto'});
      return true;
    }

    const render = () => view.search(query.value, true);
    const search = (value, immediate = false) => {
      kind.value = 'all';
      open('library');
      view.search(value, immediate);
    };
    nav.addEventListener('click', event => {
      const area = event.target.closest('[data-area]')?.dataset.area;
      if (area) open(area, true);
    });
    kind.addEventListener('change', render);
    open(new URLSearchParams(location.search).get('panel')) || open('home');
    document.addEventListener('DOMContentLoaded', () => {
      const view = globalThis.MarianaEditorialFlow;
      if (!view) return;
      const edition = view.bundled(globalThis.MARIANA_SOURCES);
      view.mount(byId('portable-editorial'))?.update(edition);
      view.mount(byId('portable-discovery'), {frontPage:false})?.update({
        ...edition,
        sections:edition.sections.filter(section => ['publisher-editions','press-links','festival-links','discovery-links'].includes(section.key)),
      });
    }, {once:true});
    render();
    return {open, render, search};
  }

  globalThis.MarianaWorkspace = {makeLibrary, mount};
})();
