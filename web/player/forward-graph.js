'use strict';

// Both the standalone player and native offline snapshots use this renderer.
(() => {
  const ns = 'http://www.w3.org/2000/svg';
  const ink = '#e9eef6', muted = '#adbbcc', edge = '#71849b', accent = '#67e8ba';
  const padding = 18, gutter = 70, cardHeight = 46, rowGap = 22;

  function element(tag, attrs, text) {
    const node = document.createElementNS(ns, tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function render(container, {bindings, edges, path}) {
    container.replaceChildren();
    const targets = new Map(bindings);
    const names = [...new Set([...targets.keys(), ...edges.flat()])].sort();
    if (!names.length) return;
    const outgoing = new Map(names.map(name => [name, []]));
    const incoming = new Map(names.map(name => [name, 0]));
    for (const [from, to] of edges) {
      outgoing.get(from).push(to);
      incoming.set(to, incoming.get(to) + 1);
    }
    // Longest distance from a root puts all arrows in the same direction.
    const depth = new Map(names.map(name => [name, 0]));
    const ready = names.filter(name => incoming.get(name) === 0);
    for (const from of ready) {
      for (const to of outgoing.get(from)) {
        depth.set(to, Math.max(depth.get(to), depth.get(from) + 1));
        incoming.set(to, incoming.get(to) - 1);
        if (incoming.get(to) === 0) ready.push(to);
      }
    }
    const layers = [];
    for (const name of names) (layers[depth.get(name)] ??= []).push(name);
    const shortcuts = edges.filter(([a,b]) => depth.get(b) > depth.get(a) + 1);
    // Use lanes above the cards for edges which skip a layer.
    const laneEnds = [], lanes = new Map();
    const key = (a,b) => a + ':' + b;
    shortcuts.sort(([fromA, toA], [fromB, toB]) =>
      depth.get(fromA) - depth.get(fromB) || depth.get(toA) - depth.get(toB));
    for (const [a, b] of shortcuts) {
      let lane = laneEnds.findIndex(end => end < depth.get(a));
      if (lane < 0) lane = laneEnds.length;
      laneEnds[lane] = depth.get(b);
      lanes.set(key(a,b), lane);
    }
    const top = padding + (laneEnds.length ? 14 + laneEnds.length * 8 : 0);
    const maxRows = Math.max(...layers.map(layer => layer.length));
    const positions = new Map();
    let x = padding;
    for (const layer of layers) {
      const width = Math.max(122, ...layer.map(name => (name.length + 1) * 8 + 24));
      const firstY = top + (maxRows - layer.length) * (cardHeight + rowGap) / 2;
      layer.forEach((name, i) => positions.set(name, {x, y:firstY + i * (cardHeight + rowGap), width}));
      x += width + gutter;
    }
    const width = x - gutter + padding;
    const height = top + maxRows * (cardHeight + rowGap) - rowGap + padding;
    const svg = element('svg', {width, height, viewBox:'0 0 ' + width + ' ' + height,
      role:'img', 'aria-label':'Media forwarding graph, ' + names.length + ' nodes and ' + edges.length + ' directed edges'});
    svg.style.display = 'block';
    svg.style.background = '#121a25';
    const defs = element('defs', {});
    for (const [id, color] of [['ordinary',edge], ['selected',accent]]) {
      const arrow = element('marker', {id:'forward-arrow-' + id, viewBox:'0 0 8 8', refX:8, refY:4,
        markerWidth:8, markerHeight:8, orient:'auto', markerUnits:'userSpaceOnUse'});
      arrow.append(element('path', {d:'M0 0L8 4L0 8Z', fill:color}));
      defs.append(arrow);
    }
    svg.append(defs);
    const selected = new Set(path.slice(1).map((b,i) => key(path[i], b)));
    const selectedNodes = new Set(path);
    const edgeOrder = ([from, to]) => Number(selected.has(key(from, to)));
    for (const [a, b] of [...edges].sort((first, second) => edgeOrder(first) - edgeOrder(second))) {
      const source = positions.get(a), target = positions.get(b);
      const x1 = source.x + source.width, x2 = target.x - 2;
      const y1 = source.y + cardHeight / 2, y2 = target.y + cardHeight / 2;
      const mid = (x1 + x2) / 2, lane = lanes.get(key(a,b));
      const route = lane === undefined
        ? `M${x1} ${y1} C${mid} ${y1} ${mid} ${y2} ${x2} ${y2}`
        : `M${x1} ${y1} h18 V${padding + lane * 8} H${x2 - 18} V${y2} H${x2}`;
      const active = selected.has(key(a,b));
      const line = element('path', {d:route, fill:'none', stroke:active ? accent : edge, 'stroke-width':active ? 3 : 1.5,
        'marker-end':'url(#forward-arrow-' + (active ? 'selected' : 'ordinary') + ')',
        'data-from':a, 'data-to':b, 'data-selected':active});
      line.append(element('title', {}, '@' + a + ' → @' + b));
      svg.append(line);
    }
    for (const name of names) {
      const {x,y,width} = positions.get(name);
      const active = selectedNodes.has(name), binding = targets.get(name);
      const terminal = outgoing.get(name).length === 0;
      let label = 'Forwards';
      if (terminal) {
        if (!binding) label = 'Unbound';
        else if (binding.startsWith('library:')) label = 'Library recording';
        else if (binding.startsWith('youtube:')) label = 'YouTube recording';
        else label = 'Media URL';
      }
      const group = element('g', {'data-node':name, transform:'translate(' + x + ' ' + y + ')'});
      group.append(element('title', {}, '@' + name + ' · ' + label + (binding ? ' · ' + binding : '')));
      group.append(element('rect', {width, height:cardHeight, rx:7, fill:active ? '#193c36' : '#202d3e',
        stroke:active ? accent : edge, 'stroke-width':active ? 2.5 : 1, 'stroke-dasharray':terminal && !binding ? '4 3' : 'none'}));
      group.append(element('text', {x:10,y:19,fill:ink,'font-family':'monospace','font-size':13}, '@' + name));
      group.append(element('text', {x:10,y:36,fill:muted,'font-family':'system-ui,sans-serif','font-size':11}, label));
      svg.append(group);
    }
    container.append(svg);
  }
  globalThis.MarianaForwardGraph = {render};
})();
