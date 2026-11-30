'use strict';

(() => {
  const advisoryNamespaces = new Set(['http://www.itunes.com/dtds/podcast-1.0.dtd', 'https://www.itunes.com/dtds/podcast-1.0.dtd']);
  function feedAdvisory(parent) {
    const tag = Array.from(parent?.children || []).find(child =>
      advisoryNamespaces.has(child.namespaceURI) && child.localName === 'explicit');
    if (!tag) return undefined;
    const value = tag.textContent.trim().toLowerCase();
    if (['1', 'yes', 'true', 'explicit'].includes(value)) return 'explicit';
    if (['0', 'no', 'false', 'clean'].includes(value)) return 'clean';
    return null;
  }
  function fromEpisode(node) {
    const own = feedAdvisory(node);
    return own === undefined ? feedAdvisory(node.parentElement) ?? null : own;
  }
  function labeledTitle(item) {
    if (item.publisherAdvisory === 'explicit') return item.title + ' · Explicit (publisher)';
    if (item.publisherAdvisory === 'clean') return item.title + ' · Clean (publisher)';
    return item.title;
  }
  window.MarianaFeedLabels = {fromEpisode, labeledTitle};
})();
