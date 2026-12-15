// The build embeds the same harmonic coefficients used by the native synth.
(() => {
  'use strict';
  const size = 2048, rate = 44100;
  function waves(name, maxPartials = 32) {
    const rows = globalThis.MarianaTableBank?.[name];
    if (!Array.isArray(rows)) throw Error('Unknown wavetable. Enter soundbank list.');
    const tables = rows.map(row => {
      const tab = new Float64Array(size);
      for (let h = 0; h < Math.min(maxPartials, row.length); h++)
        for (let i = 0; i < size; i++) tab[i] += row[h] * Math.sin(2*Math.PI*(h+1)*i/size);
      return tab;
    });
    let peak = 0;
    for (const tab of tables) for (const v of tab) peak = Math.max(peak, Math.abs(v));
    for (const tab of tables) for (let i=0; i<size; i++) tab[i] /= peak;
    return tables;
  }
  function wav(samples) {
    const bytes = new ArrayBuffer(44+2*samples.length), d = new DataView(bytes);
    function tag(at, str) { for (let i=0; i<str.length; i++) d.setUint8(at+i,str.charCodeAt(i)); }
    tag(0,'RIFF'); d.setUint32(4,bytes.byteLength-8,true); tag(8,'WAVE'); tag(12,'fmt ');
    d.setUint32(16,16,true); d.setUint16(20,1,true); d.setUint16(22,1,true);
    d.setUint32(24,rate,true); d.setUint32(28,2*rate,true); d.setUint16(32,2,true);
    d.setUint16(34,16,true); tag(36,'data'); d.setUint32(40,2*samples.length,true);
    for(let i=0;i<samples.length;i++) d.setInt16(44+2*i,Math.round(samples[i]),true);
    return new Blob([bytes], {type:'audio/wav'});
  }
  function render(name, hz = 220) {
    if (!Number.isFinite(hz) || hz<20 || hz>4000) throw Error('Choose a frequency between 20 and 4000 Hz.');
    const tables=waves(name,Math.floor(rate*.46/hz)), samples=new Float64Array(rate*2);
    for(let i=0;i<samples.length;i++) {
      const pos=i*hz*size/rate%size, j=Math.floor(pos), k=(j+1)%size, frac=pos-j;
      const morph=(tables.length-1)*i/(samples.length-1), idx=Math.floor(morph);
      const a=tables[idx], b=tables[Math.min(idx+1,tables.length-1)];
      const v=a[j]*(1-frac)+a[k]*frac, w=b[j]*(1-frac)+b[k]*frac;
      samples[i]=(v+(w-v)*(morph-idx))*7500*Math.min(1,i/(rate*.012),(samples.length-1-i)/(rate*.08));
    }
    return wav(samples);
  }
  function list(family) {
    const names=Object.keys(globalThis.MarianaTableBank);
    const hits=names.filter(n=>!family || n.startsWith(family+'-'));
    if(!hits.length) throw Error('Choose a family: '+[...new Set(names.map(n=>n.split('-')[0]))].join(', '));
    return hits.join(' · ');
  }
  function table(name) { return wav(waves(name).flatMap(t=>Array.from(t,v=>32000*v))); }

  async function readSamplePack(file) {
    const limit = 128 * 1024 * 1024;
    const sampleLimit = 32 * 1024 * 1024;
    const metadataLimit = 256 * 1024;
    if (file.size > limit + 2 * metadataLimit) throw Error('Studio pack exceeds the import size limit.');
    if (!globalThis.crypto?.subtle) throw Error('Pack verification requires a secure player origin.');
    const buffer = await file.arrayBuffer();
    const view = new DataView(buffer);
    const decoder = new TextDecoder('utf-8', {fatal:true});
    const entries = new Map();
    let offset = 0;
    let audioBytes = 0;

    // Native exports use stored ZIP members with sizes in the local headers.
    // Read only manifest and sample bytes, with no archive path extraction.
    while (offset + 4 <= buffer.byteLength && view.getUint32(offset, true) === 0x04034b50) {
      if (offset + 30 > buffer.byteLength || entries.size >= 257) throw Error('Invalid studio pack.');
      const flags = view.getUint16(offset + 6, true);
      const method = view.getUint16(offset + 8, true);
      const size = view.getUint32(offset + 18, true);
      const nameSize = view.getUint16(offset + 26, true);
      const nameStart = offset + 30;
      const start = nameStart + nameSize + view.getUint16(offset + 28, true);
      if ((flags & ~0x800) || method || size !== view.getUint32(offset + 22, true)
          || nameSize > 40 || start + size > buffer.byteLength) {
        throw Error('Use a studio pack exported by Mariana.');
      }
      const name = decoder.decode(new Uint8Array(buffer, nameStart, nameSize));
      const manifest = name === 'manifest.json';
      if (entries.has(name) || (!manifest && !/^samples\/[0-9a-f]{24}\.wav$/.test(name))
          || size > (manifest ? metadataLimit : sampleLimit)) {
        throw Error('Invalid studio pack entry.');
      }
      if (!manifest) audioBytes += size;
      if (audioBytes > limit) throw Error('Studio pack exceeds the import size limit.');
      entries.set(name, new Uint8Array(buffer, start, size));
      offset = start + size;
    }
    if (!entries.has('manifest.json') || offset + 4 > buffer.byteLength
        || view.getUint32(offset, true) !== 0x02014b50) {
      throw Error('Expected a Mariana studio sample pack.');
    }
    const manifest = JSON.parse(decoder.decode(entries.get('manifest.json')));
    if (manifest?.format !== 'mariana-studio-samples-v1' || !Array.isArray(manifest.samples)
        || !manifest.samples.length || manifest.samples.length !== entries.size - 1) {
      throw Error('Invalid studio pack manifest.');
    }
    const encoder = new TextEncoder();
    async function sha256(data) {
      const hash = await crypto.subtle.digest('SHA-256', data);
      return Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, '0')).join('');
    }
    const kinds = new Set(['sfx','foley','one-shot','loop','instrument-render','wavetable']);
    const label = (value, max) => typeof value === 'string' && value.length > 0
      && Array.from(value).length <= max && !/[\u0000-\u001f\u007f]/.test(value);
    const samples = [];
    for (const sample of manifest.samples) {
      const filename = `samples/${sample?.id}.wav`;
      const audio = entries.get(filename);
      if (!audio || audio.length < 44 || !label(sample.name, 120) || !kinds.has(sample.kind)
          || !Array.isArray(sample.tags) || sample.tags.length > 24
          || !sample.tags.every(tag => label(tag, 60))) throw Error('Invalid studio sample.');
      entries.delete(filename);
      const digest = await sha256(audio);
      const identity = await sha256(encoder.encode(JSON.stringify([digest, sample.name, sample.kind, sample.tags])));
      if (digest !== sample.sha256 || !/^[0-9a-f]{24}$/.test(sample.id) || identity.slice(0, 24) !== sample.id
          || decoder.decode(audio.subarray(0, 4)) !== 'RIFF' || decoder.decode(audio.subarray(8, 12)) !== 'WAVE') {
        throw Error('A studio sample failed its integrity check.');
      }
      samples.push({id:sample.id, name:sample.name, kind:sample.kind, tags:sample.tags,
        file:new File([audio], sample.id + '.wav', {type:'audio/wav'})});
    }
    return samples;
  }

  globalThis.MarianaSoundbank={list,render,table,readSamplePack};
})();
