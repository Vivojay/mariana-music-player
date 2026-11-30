'use strict';
(() => {
  const usage = 'forward bind NAME LIBRARY_NUMBER|PUBLIC_MEDIA_URL · add/remove FROM TO · unbind/resolve/play NAME · viewgraph [NAME] [--visual]';
  function name(value) {
    if (typeof value !== 'string' || !/^@?[A-Za-z][A-Za-z0-9_-]{0,47}$/.test(value)) throw Error('Use a route name beginning with a letter and up to 47 more letters, digits, hyphens or underscores.');
    return value.replace(/^@/, '').toLowerCase();
  }
  function publicURL(value) {
    let url;
    try { url = new URL(value); } catch { return null; }
    if (value.length > 1024 || url.protocol !== 'https:' || url.username || url.password || url.port ||
        url.href.includes('?') || url.href.includes('#') || !/\.(?:mp3|mp4|m4a|m4v|m4b|ogg|oga|ogv|opus|wav|flac|webm)$/i.test(url.pathname)) return null;
    const archive = url.hostname === 'archive.org' && /^\/download\/[A-Za-z0-9_-]+\/.+/.test(url.pathname);
    const commons = url.hostname === 'upload.wikimedia.org' && url.pathname.startsWith('/wikipedia/commons/');
    return archive || commons ? url.href : null;
  }
  function targetValid(value) {
    return typeof value === 'string' && (/^library:[a-zA-Z0-9_-]{1,100}$/.test(value) || publicURL(value) === value);
  }
  class Graph {
    constructor(stored) {
      this.bindings = new Map();
      this.edges = new Map();
      if (stored == null) return;
      if (!Array.isArray(stored.bindings) || !Array.isArray(stored.edges) || stored.bindings.length > 256 ||
          stored.edges.length > 1024) throw Error('Invalid stored forwarding graph.');
      for (const [node, target] of stored.bindings) {
        if (name(node) !== node || !targetValid(target) || this.bindings.has(node)) throw Error('Invalid stored forwarding binding.');
        this.bindings.set(node, target);
      }
      for (const [from, to] of stored.edges) {
        if (name(from) !== from || name(to) !== to || this.edges.get(from)?.has(to)) throw Error('Invalid stored forwarding edge.');
        this.add(from, to);
      }
      this.validate();
    }
    add(from, to) {
      if (!this.edges.has(from)) this.edges.set(from, new Set());
      this.edges.get(from).add(to);
    }
    nodes() {
      const nodes = new Set([...this.bindings.keys(), ...this.edges.keys()]);
      for (const children of this.edges.values()) for (const child of children) nodes.add(child);
      return [...nodes].sort();
    }
    validate() {
      const nodes = this.nodes(), counts = new Map(nodes.map(node => [node, 0]));
      let edges = 0;
      for (const children of this.edges.values()) for (const child of children) {
        counts.set(child, counts.get(child) + 1); edges++;
      }
      if (nodes.length > 256 || edges > 1024) throw Error('A forwarding graph supports up to 256 names and 1024 rules.');
      const ready = nodes.filter(node => !counts.get(node));
      for (const node of ready) for (const child of this.edges.get(node) || []) {
        counts.set(child, counts.get(child) - 1);
        if (!counts.get(child)) ready.push(child);
      }
      if (ready.length !== nodes.length) throw Error('This rule would create a forwarding cycle.');
    }
    serialize() {
      const edges = [];
      for (const [node, children] of this.edges) for (const child of children) edges.push([node, child]);
      return {bindings:[...this.bindings], edges};
    }
    resolve(start) {
      const queue = [start], parent = new Map([[start, null]]);
      for (const node of queue) {
        const children = this.edges.get(node);
        if (!children?.size && this.bindings.has(node)) {
          const path = [];
          for (let cursor = node; cursor !== null; cursor = parent.get(cursor)) path.push(cursor);
          path.reverse();
          const target = this.bindings.get(node);
          return {path, target, text:path.map(step => '@' + step).join(' -> ') + ' [' + target + ']'};
        }
        for (const child of [...(children || [])].sort()) if (!parent.has(child)) {
          parent.set(child, node); queue.push(child);
        }
      }
      throw Error('No bound terminal is reachable from @' + start + '. Use forward bind on a destination.');
    }
    view(result) {
      const lines = result ? [result.text] : [];
      const selected = new Map(result?.path.slice(1).map((node,i) => [result.path[i], node]));
      for (const node of this.nodes()) {
        const children = this.edges.get(node);
        if (!children?.size) lines.push('@' + node + ' = ' + (this.bindings.get(node) || '(unbound)'));
        for (const child of [...(children || [])].sort()) {
          lines.push((selected.get(node) === child ? '* ' : '  ') + '@' + node + ' -> @' + child);
        }
      }
      return lines.join('\n') || 'No media forwarding rules or bindings.';
    }
  }
  function create({key, storage, locks, library, play, announce, showDiagram}) {
    function read() {
      const text = storage().getItem(key);
      if (text !== null && text.length > 1024 * 1024) throw Error('Invalid stored forwarding graph.');
      return new Graph(text === null ? null : JSON.parse(text));
    }
    function diagram(start) {
      const graph = read();
      const result = start ? graph.resolve(name(start)) : null;
      return {...graph.serialize(), path:result?.path || [], text:graph.view(result)};
    }
    async function command([action = 'help', ...args]) {
      action = action.toLowerCase();
      if (action === 'help' && !args.length) return usage;
      if (action === 'viewgraph') {
        const visual = args.at(-1) === '--visual';
        const names = visual ? args.slice(0, -1) : args;
        if (names.length > 1) throw Error(usage);
        const start = names.length ? name(names[0]) : null;
        const model = diagram(start);
        if (visual) showDiagram(start, model);
        return model.text;
      }
      if (['resolve', 'play'].includes(action) && args.length === 1) {
        const result = read().resolve(name(args[0]));
        if (action === 'resolve') return result.text;
        announce(result.text);
        await play(result.target);
        return '';
      }
      const edit = (['bind', 'add', 'remove'].includes(action) && args.length === 2) || (action === 'unbind' && args.length === 1);
      if (!edit) throw Error(usage);
      const node = name(args[0]);
      let value;
      if (action === 'bind') {
        if (/^[1-9][0-9]*$/.test(args[1])) {
          const item = library()[Number(args[1])-1];
          if (!item || item.url || item.tabOnly || typeof item.id !== 'string' || !/^[a-zA-Z0-9_-]{1,100}$/.test(item.id)) throw Error('Choose a stored recording from library list.');
          value = 'library:' + item.id;
        } else {
          value = publicURL(args[1]);
          if (!value) throw Error('Bind a local library number or a public, query-free media file on archive.org/download or upload.wikimedia.org/wikipedia/commons.');
        }
      } else if (action !== 'unbind') value = name(args[1]);
      if (!locks?.request) throw Error('Saving forwarding rules requires a secure browser context with Web Locks.');
      await locks.request(key, () => {
        const graph = read();
        if (action === 'bind') graph.bindings.set(node, value);
        if (action === 'unbind') graph.bindings.delete(node);
        if (action === 'add') graph.add(node, value);
        if (action === 'remove') {
          const children = graph.edges.get(node);
          children?.delete(value);
          if (!children?.size) graph.edges.delete(node);
        }
        graph.validate();
        storage().setItem(key, JSON.stringify(graph.serialize()));
      });
      return 'Media forwarding graph saved.';
    }
    function names() {
      try { return read().nodes(); } catch { return []; }
    }
    return {command, diagram, key, names};
  }
  function history(tokens, raw) {
    if (tokens[0]?.toLowerCase() !== 'forward' || tokens[1]?.toLowerCase() !== 'bind') return raw;
    if (tokens.length !== 4 || !/^@?[A-Za-z][A-Za-z0-9_-]{0,47}$/.test(tokens[2])) return null;
    if (/^[1-9][0-9]*$/.test(tokens[3])) return raw;
    const url = publicURL(tokens[3]);
    return url ? 'forward bind ' + tokens[2] + ' ' + url : null;
  }
  globalThis.MarianaForwarding = {create, history};
})();
