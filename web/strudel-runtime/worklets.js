// Strudel 1.3 embeds its worklet modules as base64 JavaScript. The two isolated
// renderers permit blob scripts. Keep one URL per embedded module so the browser
// can cache registrations in each AudioWorklet just as it would for the original.
(() => {
  'use strict';
  const prototype = globalThis.AudioWorklet?.prototype;
  if (!prototype) return;
  const addModule = prototype.addModule;
  const prefix = 'data:text/javascript;base64,';
  const urls = new Map();
  prototype.addModule = function (source, options) {
    if (typeof source !== 'string' || !source.startsWith(prefix)) return addModule.call(this, source, options);
    let href = urls.get(source);
    if (!href) {
      const bytes = Uint8Array.from(atob(source.slice(prefix.length)), char => char.charCodeAt(0));
      href = URL.createObjectURL(new Blob([bytes], {type:'text/javascript'}));
      urls.set(source, href);
    }
    return addModule.call(this, href, options);
  };
})();
