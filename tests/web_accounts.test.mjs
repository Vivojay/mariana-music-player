import assert from 'node:assert/strict';
import {webcrypto} from 'node:crypto';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const providers=JSON.parse(readFileSync(new URL('../mariana/connection_providers.json',import.meta.url)));
const source=readFileSync(new URL('../web/player/accounts.js',import.meta.url),'utf8');
class Element {
  children=[]; value=''; _text='';
  set textContent(text){this.children=[];this._text=String(text);}
  get textContent(){return this._text;}
  constructor(tag){this.tag=tag;}
  append(...items){this.children.push(...items);if(this.tag==='select'&&!this.value)this.value=items[0].value;}
  replaceChildren(){this.children=[];}
  focus(){} scrollIntoView(){}
}
function storage(){
  const map=new Map();
  return {getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v),removeItem:k=>map.delete(k),map};
}
function app({href='https://player.test/music/',client='',snap='',session=storage(),windowFeatures={},fetch=()=>{throw Error('unexpected network')}}={}){
  const elements=new Map(), local=storage();
  const document={createElement:t=>new Element(t),getElementById:id=>{
    if(!elements.has(id))elements.set(id,new Element(id==='account-provider'?'select':'div'));
    return elements.get(id);
  }};
  const location=new URL(href); let redirected='';
  location.assign=target=>{redirected=target};
  const window={MarianaAccountConfig:{providers,spotifyClientId:client,snapchatClientId:snap},isSecureContext:true,...windowFeatures};
  const history={replaceState(_a,_b,url){location.href=url;}};
  vm.runInNewContext(source,{window,document,location,history,fetch,crypto:webcrypto,TextEncoder,setTimeout,clearTimeout,
    URL,URLSearchParams,Uint8Array,btoa,localStorage:local,sessionStorage:session});
  return {window,session,local,elements,location,redirected:()=>redirected,run:args=>window.MarianaAccounts.command(args)};
}

test('public links work on the web without configuration and never assert ownership',async()=>{
  const player=app();
  await player.run(['link','bandcamp','summer']);
  assert.equal(player.local.getItem('mariana.profile.v1.bandcamp'),'summer');
  assert.equal(player.elements.get('account-detail').children[0].textContent,'This build offers public links for Bandcamp.');
  await assert.rejects(player.run(['link','bandcamp','//foreign.test']),/valid/);
  await assert.rejects(player.run(['connect','bandcamp']),/unavailable/);
  await player.run(['unlink','bandcamp']);
  assert.equal(player.local.getItem('mariana.profile.v1.bandcamp'),null);
});

test('browser Spotify consent uses S256, exact redirect, validates state and verifies before showing an identity',async()=>{
  const client='public-id', first=app({client});
  await first.run(['connect','spotify']);
  const auth=new URL(first.redirected()), state=auth.searchParams.get('state');
  assert.equal(auth.origin,'https://accounts.spotify.com');
  assert.equal(auth.searchParams.get('code_challenge_method'),'S256');
  assert.equal(auth.searchParams.get('redirect_uri'),'https://player.test/music/');
  const job=JSON.parse(first.session.getItem('mariana.spotify.consent.v1'));
  const challenge=Buffer.from(await webcrypto.subtle.digest('SHA-256',new TextEncoder().encode(job.verifier))).toString('base64url');
  assert.equal(auth.searchParams.get('code_challenge'),challenge);
  const calls=[];
  const second=app({client,session:first.session,href:'https://player.test/music/?code=secret-code&state='+state,
    fetch:async(url,init)=>{
      calls.push([url,init]);
      if(url.endsWith('/token')){assert.equal(init.body.get('code_verifier'),job.verifier);return Response.json({access_token:'fixture-token',expires_in:3600});}
      assert.equal(init.headers.Authorization,'Bearer fixture-token');
      if(url.endsWith('/me'))return Response.json({account_id:'id',display_name:'Verified name'});
      return Response.json({items:[{name:'Road music'}]});
    }});
  await new Promise(resolve=>setTimeout(resolve,20));
  assert.match(second.elements.get('account-detail').children[0].textContent,/Verified name/);
  assert.equal(second.location.search,'');
  assert.equal(second.session.getItem('mariana.spotify.consent.v1'),null);
  assert.equal(await second.run(['activity','spotify']),'Road music');
  assert.equal(second.local.map.size,0);
  await second.run(['disconnect','spotify']);
  assert.doesNotMatch(second.elements.get('account-detail').children[0].textContent,/Verified name/);
  const stale=storage();stale.setItem('mariana.spotify.consent.v1',JSON.stringify(job));
  const wrong=app({client,session:stale,href:'https://player.test/music/?code=ignored&state=other'});
  await new Promise(resolve=>setTimeout(resolve,0));
  assert.match(wrong.elements.get('account-feedback').textContent,/unmatched/);
});

test('Snapchat verifies the external ID through Login Kit before displaying a signed-in profile',async()=>{
  const snap='snap-public-client', first=app({snap});
  await first.run(['connect','snapchat']);
  const url = new URL(first.redirected());
  assert.equal(url.origin,'https://accounts.snapchat.com');
  assert.match(url.searchParams.get('scope'),/user.external_id/);
  const second = app({snap,session:first.session,href:'https://player.test/music/?code=snapcode&state='+url.searchParams.get('state'),
    fetch:async(target,request)=>{
      if(target.endsWith('/token')) return Response.json({access_token:'snap-fixture',expires_in:3600});
      assert.equal(new URL(target).origin,'https://kit.snapchat.com');
      assert.equal(request.headers.Authorization,'Bearer snap-fixture');
      return Response.json({data:{me:{externalId:'stable-id',displayName:'Stage name'}}});
    }});
  await new Promise(resolve=>setTimeout(resolve,12));
  assert.match(second.elements.get('account-detail').children[0].textContent,/Stage name/);
  await second.run(['disconnect','snapchat']);
  assert.doesNotMatch(second.elements.get('account-detail').children[0].textContent,/Stage name/);
});

test('an expired Spotify grant must keep its verified subject and cannot return activity after disconnect',async()=>{
  async function connect(refreshHandler,who){
    const client='public-id',start=app({client}); await start.run(['connect','spotify']);
    const state=new URL(start.redirected()).searchParams.get('state');
    const player=app({client,session:start.session,href:'https://player.test/music/?code=test&state='+state,
      fetch:async(url,options)=>{
        if(url.endsWith('/token')){
          if(options.body.get('grant_type')==='refresh_token')return refreshHandler();
          return Response.json({access_token:'first',refresh_token:'refresh',expires_in:1});
        }
        if(url.endsWith('/me'))return Response.json({account_id:options.headers.Authorization==='Bearer first'?'original':who,id:'public'});
        throw Error('unexpected activity read');
      }});
    await new Promise(resolve=>setTimeout(resolve,12));return player;
  }
  const rotated=()=>Response.json({access_token:'second',refresh_token:'next',expires_in:3600});
  const mismatch=await connect(rotated,'different');
  await assert.rejects(mismatch.run(['activity','spotify']),/different account/);
  assert.doesNotMatch(mismatch.elements.get('account-detail').children[0].textContent,/Signed in/);
  let release;
  const pending=await connect(()=>new Promise(resolve=>{release=resolve;}),'original');
  const activity=pending.run(['activity','spotify']);
  await pending.run(['disconnect','spotify']); release(rotated());
  await assert.rejects(activity,/session changed/);
});

test('authorization in a second window completes in the playing tab without navigating it',async()=>{
  let authURL;let closed=false;
  const popupSession=storage();
  const popup={opener:true,sessionStorage:popupSession,location:{replace(url){authURL=new URL(url);}},close(){closed=true;}};
  const first=app({client:'public',windowFeatures:{open:()=>popup,BroadcastChannel,setTimeout,clearTimeout},fetch:async(url)=>{
    if(url.endsWith('/token'))return Response.json({access_token:'test',expires_in:3600});
    return Response.json({account_id:'same',display_name:'Stayed here'});
  }});
  await first.run(['connect','spotify']);
  assert.equal(first.redirected(),'');assert.equal(popup.opener,null);
  app({client:'public',session:popupSession,href:'https://player.test/music/?code=one-time&state='+authURL.searchParams.get('state'),
    windowFeatures:{BroadcastChannel,close(){closed=true;}}});
  for(let attempt=0;attempt<50 && !first.elements.get('account-detail').children[0].textContent.includes('Stayed here');attempt++){
    await new Promise(resolve=>setTimeout(resolve,10));
  }
  assert.equal(closed,true);
  assert.equal(first.location.href,'https://player.test/music/');
  assert.match(first.elements.get('account-detail').children[0].textContent,/Stayed here/);
});

test('named browser listeners keep private native sessions out of portable setup', async () => {
  let requests = 0;
  const player = app({href:'http://127.0.0.1:8767/',
    windowFeatures:{MarianaProfiles:{current:'studio', key:value=>'fixture:studio:'+value}},
    fetch:()=>{ requests++; throw Error('unexpected host request'); }});
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.equal(requests, 0);
  await player.run(['link','bandcamp','listener']);
  assert.equal(player.local.getItem('mariana.profile.v1.bandcamp'), null);
  assert.equal(player.local.getItem('fixture:studio:mariana.profile.v1.bandcamp'), 'listener');
  assert.match(await player.run(['setup']), /Choose a service/);
  player.elements.set('karaoke-demo', new Element('button'));
  assert.match(await player.run(['setup','karaoke']), /duet/);
  const form = new Element('form');
  let focused = false;
  form.elements = {catalog:{value:''},term:{focus(){focused = true;}}};
  player.elements.set('catalog-search', form);
  assert.match(await player.run(['setup','audiobooks']), /public catalog/);
  assert.equal(form.elements.catalog.value, 'book');
  assert.equal(focused,true);
});

test('Android offers a visible YouTube Music destination without linking to a Mariana account',async()=>{
  const appView=app({href:'https://app.mariana.invalid/index.html'});
  const picker=appView.elements.get('account-provider');
  picker.value='youtube';picker.onchange();
  const detail=appView.elements.get('account-detail');
  const handoff=detail.children[1].children[0];
  assert.match(detail.children[0].textContent,/outside Mariana/);
  assert.equal(handoff.href,'https://music.youtube.com/');
  assert.equal(detail.children[1].children[1].href,'https://www.youtube.com/');
  assert.equal(detail.children[1].children[1].target,'_self');
  assert.equal(handoff.target,'_self');
  assert.equal(handoff.rel,'noopener noreferrer');
  assert.equal(appView.redirected(),'');
  assert.equal(appView.local.map.size,0);
  assert.equal(appView.session.map.size,0);
  await appView.run(['link','youtube','UC'+'a'.repeat(22)]);
  assert.equal(detail.children[1].children[0].href,'https://music.youtube.com/');
  assert.match(detail.children.at(-1).children[0].href,/\/channel\/UCa+/);
});

test('YouTube recording handoff needs a tap, supports discard and never reuses a stale destination',async()=>{
  const id='aBcDeFg_-09';
  const player=app({href:'https://app.mariana.invalid/index.html'});
  await Promise.resolve();
  const message=await player.run(['handoff','youtube',id]);
  assert.match(message,/Tap Open/);
  const detail=player.elements.get('account-detail');
  const form=detail.children.find(row=>row.children[0]?.textContent==='Listen in YouTube Music');
  assert.equal(form.open,true);
  const [, ,field,result]=form.children;
  const input=field.children[0].children[0], prepare=field.children[1];
  const dest='https://music.youtube.com/watch?v='+id;
  assert.equal(result.children[0].href,dest);
  assert.equal(result.children[0].target,'_self');
  assert.equal(result.children[0].rel,'noopener noreferrer');
  await result.children[1].onclick();
  assert.equal(input.value,'');
  assert.equal(result.children.length,0);
  for(const link of ['https://youtu.be/'+id,'https://www.youtube.com/watch?v='+id,dest,id]){
    input.value=link;input.oninput();
    assert.equal(result.children.length,0);
    await prepare.onclick();
    assert.equal(result.children[0].href,dest);
  }
  for(const link of [dest+'&list=foo',dest+'#f','https://example.invalid/watch?v='+id,'https://evil@music.youtube.com/watch?v='+id,
      'https://music.youtube.com:555/watch?v='+id,'javascript:alert(0)',id+'a',id.slice(1)]){
    input.value=link;input.oninput();await prepare.onclick();
    assert.match(result.textContent,/clean HTTPS/);
    assert.equal(result.children.length,0);
  }
  assert.equal(player.redirected(),'');
  assert.equal(player.session.map.size,0);
  assert.equal(player.local.map.size,0);
  for(const args of [['youtube',id,id],['youtube',dest],['spotify',id],['youtube','invalid']]){
    await assert.rejects(player.run(['handoff',...args]),/11-character/);
  }
});

test('HTTPS browser handoffs open outside the player and Android only accepts a canonical target',async()=>{
  const id='aBcDeFg_-09', url='https://music.youtube.com/watch?v='+id;
  const player=app();
  await Promise.resolve();
  await player.run(['handoff','youtube']);
  const detail=player.elements.get('account-detail');
  const form=detail.children.find(row=>row.children[0]?.textContent==='Listen in YouTube Music');
  assert.equal(form.children[3].children.length,0);
  form.children[2].children[0].children[0].value=id;
  await form.children[2].children[1].onclick();
  assert.equal(form.children[3].children[0].target,'_blank');
  assert.equal(form.children[3].children[0].href,url);
  for(const options of [{href:'http://insecure.test/'},{windowFeatures:{MarianaNativeShell:'ios'}}]){
    await assert.rejects(app(options).run(['handoff','youtube',id]),/requires Android/);
  }
  const activity=readFileSync(new URL('../mobile/android/app/src/main/java/org/marianaplayer/app/MainActivity.java',import.meta.url),'utf8');
  const literal=activity.match(/isYouTubeRecording\(Uri url\)[^}]*?\.matches\(("[^"]+")\)/)[1];
  const accepted=new RegExp('^(?:'+JSON.parse(literal)+')$');
  assert.ok(accepted.test(url));
  for(const other of [url+'#s',url+'&list=x',url.slice(1),url.replace('music.',''),url.replace('music','user@music'),
      url.replace('https','http'),url.replace('music.','musicX'),url.replace('watch?','watchX'),url+'a']){
    assert.equal(accepted.test(other),false);
  }
  assert.match(activity,/request\.isForMainFrame\(\) && request\.hasGesture\(\).*isYouTubeRecording\(url\)/);
});

test('Android offers an explicit standard YouTube fallback and discards both destinations together',async()=>{
  const player=app({href:'https://app.mariana.invalid/index.html'});
  await Promise.resolve();
  const id='aBcDeFg_-09';
  await player.run(['handoff','youtube',id]);
  const form=player.elements.get('account-detail').children.find(el=>el.children[0]?.textContent==='Listen in YouTube Music');
  const result=form.children[3], target=result.children[2];
  assert.equal(target.href,'https://www.youtube.com/watch?v='+id);
  assert.equal(target.target,'_self');
  assert.equal(target.rel,'noopener noreferrer');
  assert.equal(player.redirected(),'');
  assert.equal(player.session.map.size+player.local.map.size,0);
  const activity=readFileSync(new URL('../mobile/android/app/src/main/java/org/marianaplayer/app/MainActivity.java',import.meta.url),'utf8');
  const literal=activity.match(/isYouTubeWatch\(Uri url\)[^}]*?\.matches\(("[^"]+")\)/)[1];
  const accepted=new RegExp('^(?:'+JSON.parse(literal)+')$');
  assert.ok(accepted.test(target.href));
  for(const other of [target.href+'#x',target.href+'&list=foo',target.href.replace('www.','user@www.'),
    target.href.replace('https','http'),target.href.replace('youtube.com','youtube.com.example.org')]){
    assert.equal(accepted.test(other),false);
  }
  assert.match(activity,/request\.isForMainFrame\(\) && request\.hasGesture\(\).*isYouTubeWatch\(url\)/);
  await result.children[1].onclick();
  assert.equal(result.children.length,0);
});
