import assert from 'node:assert/strict';
import test from 'node:test';
import '../web/player/companion-explore.js';

class Element {
  constructor(tag,text='') {
    this.tag = tag;
    this.textContent = text;
    this.children = [];
    this.dataset = {};
    this.attrs = {};
  }
  append(...children) {
    for (const child of children) {
      if (child.parent) child.parent.children = child.parent.children.filter(item=>item!==child);
      child.parent = this;
      this.children.push(child);
    }
  }
  add(child) { this.append(child); }
  replaceChildren() { this.children=[]; }
  setAttribute(name,value) { this.attrs[name]=value; }
  removeAttribute(name) { delete this.attrs[name]; }
  focus() {}
  scrollIntoView() {}
  all() { return [this,...this.children.flatMap(child=>child.all())]; }
  querySelectorAll() { return this.all().filter(el=>el.dataset.exec); }
  find(label) { return this.all().find(el=>el.textContent===label); }
}
test('Flow and Console retain one catalogue and clear private pages on revoke', async () => {
  const original = {document:globalThis.document,Option:globalThis.Option};
  const roots = new Map();
  const get = id => {
    if (!roots.has(id)) roots.set(id,new Element('div'));
    return roots.get(id);
  };
  globalThis.document = {body:{dataset:{mode:'flow'}},getElementById:get,createElement:tag=>new Element(tag)};
  globalThis.Option=Element;
  try {
    const sent=[];
    let finish;
    const request = data => {
      if (data.key==='second') return new Promise(resolve=>{finish=resolve;});
      if (data.key==='busy') throw Error('MusicBrainz returned HTTP 503');
      if (data.view==='apple') return {request:data,title:'Apple results for '+data.key,rows:[]};
      if (data.key==='partial') return {request:data,title:'Partial results',rows:[
        {title:'Example',kind:'Artist',target:{view:'artist',key:'busy'}}]};
      if (data.view==='artist') return {request:data,title:'Artist home',rows:[],types:['album','ep'],follow:data.key};
      return {request:data,title:'Matches',rows:[{title:'Example',kind:'Artist',target:{view:'artist',key:'artist-id'}}]};
    };
    const ui=globalThis.MarianaExplore.mount({request,send:text=>sent.push(text),current:()=>({artist:'Example'})});
    assert.equal(ui.command('explore Example'),false);
    ui.enable(true);
    assert.equal(ui.command('explore Example'),true);
    await Promise.resolve();
    assert.ok(get('catalogue-flow').find('Example'));
    ui.mode('console');
    assert.ok(!get('catalogue-flow').find('Example'));
    assert.ok(get('catalogue-compact').find('Example'));
    ui.command('explore open 1');
    await Promise.resolve();
    assert.ok(get('catalogue-compact').find('Artist home'));
    get('catalogue-compact').find('Follow artist').onclick();
    get('compact-capture').find('Save frame').onclick();
    assert.deepEqual(sent,['artist follow artist-id','clip snap']);
    ui.command('explore back');
    assert.ok(get('catalogue-compact').find('Matches'));
    ui.command('explore partial');
    await Promise.resolve();
    ui.command('explore open 1');
    await Promise.resolve();
    assert.ok(get('catalogue-compact').find('Partial results'));
    assert.ok(!get('catalogue-compact').find('Apple results for Example'));
    get('catalogue-compact').find('Find this artist on Apple Music').onclick();
    await Promise.resolve();
    assert.ok(get('catalogue-compact').find('Apple results for Example'));
    ui.command('explore second');
    ui.enable(false);
    finish({request:{},title:'Private',rows:[]});
    await Promise.resolve();
    assert.ok(!get('catalogue-compact').find('Private'));
    assert.ok(!get('catalogue-compact').find('Matches'));
  } finally { Object.assign(globalThis, original); }
});
