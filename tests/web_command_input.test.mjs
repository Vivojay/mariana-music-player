import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import fs from 'node:fs';
const source=fs.readFileSync(new URL('../web/player/command-input.js',import.meta.url),'utf8');
class Node {
  attrs=new Map(); listeners=new Map(); dataset={}; children=[]; classList={add(){}};
  textContent=''; value=''; hidden=false;
  addEventListener(name,fn){this.listeners.set(name,fn);}
  setAttribute(k,v){this.attrs.set(k,v);}
  removeAttribute(k){this.attrs.delete(k);}
  append(child){this.children.push(child);}
  replaceChildren(){this.children=[];}
  closest(){return this;}
  focus(){}
  scrollIntoView(){}
  setSelectionRange(a,b){this.selectionStart=a;this.selectionEnd=b;}
  async emit(name,payload={}){
    const event={target:this,preventDefault(){this.prevented=true;},stopPropagation(){},...payload};
    await this.listeners.get(name)?.(event); return event;
  }
}
function setup(suggest,localStorage,historyKey) {
 const ctx={localStorage,document:{createElement:()=>new Node()},setTimeout}; vm.runInNewContext(source,ctx);
 const input=new Node(),list=new Node(),status=new Node();list.id='test';
 const historyButton=new Node();
 const api=ctx.MarianaCommandInput.mount({input,list,status,suggest,historyButton,historyKey});
 return {input,list,status,api,historyButton};
}
const picks=(line,correction=false)=>['pause','play'].map(label=>({start:0,end:line.trim().length,label,value:label,appendSpace:true,correction}));
test('Tab and Shift+Tab cycle original span, arrows and touch accept without dispatch',async()=>{
 const {input,list,api}=setup(({line})=>picks(line));
 input.value='p';input.selectionStart=1;await api.refresh();
 assert.equal(input.attrs.get('aria-expanded'),'true');
 assert((await input.emit('keydown',{key:'Tab'})).prevented);assert.equal(input.value,'pause ');
 await input.emit('keydown',{key:'Tab'});assert.equal(input.value,'play ');
 await input.emit('keydown',{key:'Tab',shiftKey:true});assert.equal(input.value,'pause ');
 await input.emit('keydown',{key:'Escape'});assert(list.hidden);
 assert(!(await input.emit('keydown',{key:'Tab'})).prevented);
 input.value='p';await api.refresh();await input.emit('keydown',{key:'ArrowDown'});
 assert.equal(input.attrs.get('aria-activedescendant'),'test-option-0');
 assert((await input.emit('keydown',{key:'Enter'})).prevented);assert.equal(input.value,'pause ');assert(list.hidden);
 input.value='p';await api.refresh();
 await list.emit('click',{target:list.children[1]});assert.equal(input.value,'play ');
 assert.equal(list.hidden,true);
});
test('review retains the entire original line and pointer acceptance preserves its suffix',async()=>{
 const {input,list,api}=setup(({correctionsOnly})=>correctionsOnly?[{start:3,end:6,value:'cue',label:'cue',appendSpace:true,correction:true}]:[]);
 input.value='dj ceu B set 1';
 assert.equal(await api.review(),true);assert.equal(input.value,'dj ceu B set 1');
 await list.emit('click',{target:list.children[0]});assert.equal(input.value,'dj cue B set 1');assert.equal(input.selectionStart,7);
});
test('blur and IME dismiss any pending rows; older asynchronous results never replace newer ones',async()=>{
 let resolve;
 const {input,list,api}=setup(({line})=>line==='x'?new Promise(done=>{resolve=done;}):picks(line));
 input.value='x';const slow=api.refresh();
 input.value='p';await api.refresh();resolve([]);await slow;assert.equal(list.children.length,2);
 await input.emit('compositionstart');assert(list.hidden);
 assert(!(await input.emit('keydown',{key:'Tab',isComposing:true})).prevented);
 input.value='p';await input.emit('compositionend');await Promise.resolve();
 assert(!list.hidden);
 input.value='x';const stale=api.review();await input.emit('blur');resolve([]);assert.equal(await stale,true);assert(list.hidden);
});
test('submitted commands support draft recall and searchable history without sending it',async()=>{
  const {api,input,list,historyButton}=setup(()=>[]);
  api.remember('seek 10'); api.remember('play'); api.remember('seek 10');
  input.value='my draft';
  assert((await input.emit('keydown',{key:'ArrowUp'})).prevented); assert.equal(input.value,'seek 10');
  await input.emit('keydown',{key:'ArrowUp'}); assert.equal(input.value,'play');
  await input.emit('keydown',{key:'ArrowDown'}); await input.emit('keydown',{key:'ArrowDown'}); assert.equal(input.value,'my draft');
  input.value='seek';
  assert((await input.emit('keydown',{key:'r',ctrlKey:true})).prevented);
  assert.equal(list.children.length,1);
  assert((await input.emit('keydown',{key:'Enter'})).prevented); assert.equal(input.value,'seek 10');
  assert(list.hidden);
  input.value='pl';await historyButton.emit('click');assert.equal(list.children.length,1);
  await list.emit('click',{target:list.children[0]});assert.equal(input.value,'play');
  api.forget();input.value='';
  assert(!(await input.emit('keydown',{key:'ArrowUp'})).prevented);
});

function storage() {
  const data=new Map();
  return {getItem:key=>data.get(key), setItem:(k,v)=>data.set(k,v)};
}
test('portable history survives a reload, handles autocomplete, and restores a caret',async()=>{
  const db=storage();
  const a=setup(()=>[],db,'a');
  for (const text of ['play 2','lyrics','..','lyrics','/yl https://example','find Aiyo Ji','accounts login private']) a.api.remember(text);
  const b=setup(({line})=>picks(line),db,'a');
  b.input.value='pl'; b.input.setSelectionRange(1,1); await b.api.refresh();
  const move=key=>b.input.emit('keydown',{key});
  await move('ArrowUp'); assert.equal(b.input.value,'lyrics');
  await move('ArrowUp'); assert.equal(b.input.value,'..');
  await move('ArrowUp'); await move('ArrowUp'); assert.equal(b.input.value,'play 2');
  await move('ArrowDown');await move('ArrowDown');await move('ArrowDown');
  assert.equal(b.input.value,'pl'); assert.equal(b.input.selectionStart,1);
  const c=setup(()=>[],db,'other');
  assert(!(await c.input.emit('keydown',{key:'ArrowUp'})).prevented);
  assert.deepEqual(JSON.parse(db.getItem('a')).lines,['play 2','..','lyrics']);
});
test('portable recall respects opt-out, optional music searches, clearing and blocked storage',async()=>{
  const db=storage();
  const {api}=setup(()=>[],db,'a');
  api.manage('searches'); api.remember('find ज़िंदगी'); api.remember('find --token private');
  assert.deepEqual(JSON.parse(db.getItem('a')).lines,['find ज़िंदगी']);
  api.manage('clear'); assert.deepEqual(JSON.parse(db.getItem('a')).lines,[]);
  api.manage('off'); setup(()=>[],db,'a').api.remember('..');
  assert.equal(JSON.parse(db.getItem('a')).mode,'off');
  assert.deepEqual(JSON.parse(db.getItem('a')).lines,[]);
  const b=setup(()=>[],{getItem(){throw Error();},setItem(){throw Error();}},'a');
  b.api.remember('pause'); await b.input.emit('keydown',{key:'ArrowUp'}); assert.equal(b.input.value,'pause');
  assert.match(b.api.manage('status'),/unavailable/);
});
test('approved paired recall is held in memory and can be revoked',async()=>{
  const db=storage();
  const {input,api}=setup(()=>[],db);
  api.restore(['lyrics','..']); await input.emit('keydown',{key:'ArrowUp'});
  assert.equal(input.value,'..'); api.forget(); input.value='';
  assert(!(await input.emit('keydown',{key:'ArrowUp'})).prevented);
  assert.equal(db.getItem(undefined),undefined);
});

test('flagged and quoted searches contribute terms, preserving the current switches',async()=>{
  const db=storage(), first=setup(()=>[],db,'reader');
  first.api.manage('searches');
  first.api.remember('f "Simar Drive" --sort rating --desc 5');
  first.input.value='f ima';
  assert.equal((await first.api.refresh()).length,0);
  first.api.remember('find --sort rating --order asc Simar 15');
  assert.equal((await first.api.refresh())[0].value,'Simar');
  const {input,api}=setup(()=>[],db,'reader');
  input.value='f --sort rating --desc simra';
  const edits=await api.refresh();
  assert.equal(edits.length,1);
  await input.emit('keydown',{key:'Tab'});
  assert.equal(input.value,'f --sort rating --desc Simar');
  input.value='f radio ima';
  input.selectionStart=input.value.length;
  await input.emit('input');
  await api.refresh();
  await input.emit('keydown',{key:'Tab'});
  assert.equal(input.value,'f radio Simar');
  for(const line of ['f --sort art','f sor','f rat','f desc','f 15','f --in queue ima','f --exact --fuzzy ima']){
    input.value=line;input.selectionStart=line.length;
    assert.equal((await api.refresh()).length,0,line);
  }
  api.manage('clear');
  input.value='f ima';input.selectionStart=input.value.length;
  assert.equal((await api.refresh()).length,0);
  const fresh=setup(()=>[],db,'reader');
  fresh.input.value='f ima';
  assert.equal((await fresh.api.refresh()).length,0);
});

test('search history ignores sensitive, scoped, malformed and unknown inputs',async()=>{
  const {input,api}=setup(()=>[]);
  for(let i=0;i<2;i++){
    for(const line of ['f "token Hollow"','f --in playlist Hollow track','f --other Hollow','f "Hollow',
      'f --regex Hollow','f --sort Hollow track','f foo@Hollow','f "Hollow --sort rating"','artist search --sort Hollow']){
      api.remember(line);
    }
    api.remember('/ys "Night Drive" 15');
  }
  input.value='f hol';
  assert.equal((await api.refresh()).length,0);
  input.value='f nig';
  const rows=await api.refresh();
  assert.ok(rows.some(row=>row.value==='Night Drive'));
  assert.ok(!rows.some(row=>row.value.includes('15')));
  input.value='f Night dri';
  const choices=await api.refresh();
  assert.ok(choices.every(row=>input.value.slice(0,row.start)+row.value!=='f Night Night Drive'));
});

test('search counts follow the retained entry across filtering and eviction',async()=>{
  const db=storage();
  db.setItem('reader', JSON.stringify({mode:'searches', lines:['f --token private','f Echo --desc'],counts:[9,1]}));
  const {input,api}=setup(()=>[],db,'reader');
  input.value='f ech';
  assert.equal((await api.refresh()).length,0);
  api.remember('f Echo --desc');
  assert.equal((await api.refresh())[0].value,'Echo');
  const second=setup(()=>[],db,'reader');
  second.input.value='f ech';
  assert.equal((await second.api.refresh())[0].value,'Echo');
  second.api.manage('on');
  assert.equal((await second.api.refresh()).length,0);
  for(let i=0;i<100;i++)api.remember('play '+(i+1));
  assert.equal((await api.refresh()).length,0);
});
