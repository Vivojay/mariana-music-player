/* Calendar settings belong to this origin. The host never receives vacation dates. */
(() => {
  'use strict';
  const root=globalThis.document?.getElementById('regional-theme');
  if(!root)return;
  const html=document.documentElement;
  const storage='mariana.viewer.calendar.v1';
  let prefs={},revision=0,lastDay;
  try {prefs=JSON.parse(localStorage.getItem(storage)||'{}')||{};} catch {}
  function add(parent,type,label){
    const el=document.createElement(type);
    if(label)el.textContent=label;
    parent.append(el);
    return el;
  }
  const trigger=add(root,'button','Local themes');
  trigger.type='button';trigger.setAttribute('aria-expanded','false');
  const form=add(root,'form');form.hidden=true;
  const description=add(form,'small');
  const option=(label,type,value)=>{
    const input=add(add(form,'label',label),'input');
    input.type=type;
    if(type==='checkbox')input.checked=value;
    else input.value=value||'';
    return input;
  };
  const on=option('Show occasion themes','checkbox',prefs.on!==false);
  const region=option('Country or region','text',prefs.region);
  region.maxLength=7;region.placeholder='Auto · IN, US, IN-MH';
  const from=option('Vacation starts','date',prefs.from);
  const to=option('Vacation ends','date',prefs.to);
  const submit=add(form,'button','Apply');submit.type='submit';
  const verse=add(root,'span');
  verse.className='occasion-verse';
  const line=add(verse,'em'),credit=add(verse,'span');
  function showVerse(pair){
    const [text,author]=Array.isArray(pair)?pair:[];
    verse.hidden=typeof text!=='string'||!text;
    line.textContent=verse.hidden?'':author?'“'+text+'”':text;
    credit.textContent=author?' — '+author:'';
  }
  const iso=now=>[now.getFullYear(),String(now.getMonth()+1).padStart(2,'0'),String(now.getDate()).padStart(2,'0')].join('-');
  function guess(){
    const zone=Intl.DateTimeFormat().resolvedOptions().timeZone;
    const known={'Asia/Kolkata':'IN','Asia/Calcutta':'IN','Asia/Dubai':'AE','Asia/Tokyo':'JP',
      'Europe/London':'GB','Australia/Sydney':'AU','Europe/Paris':'FR','Asia/Singapore':'SG',
      'America/New_York':'US','America/Chicago':'US','America/Denver':'US','America/Los_Angeles':'US'};
    try{return known[zone]||new Intl.Locale(navigator.language).region||'';}catch{return '';}
  }
  function toggle(show){form.hidden=!show;trigger.setAttribute('aria-expanded',String(show));}
  trigger.onclick=()=>toggle(form.hidden);
  async function refresh(){
    const version=++revision,day=lastDay=iso(new Date());
    html.dataset.occasion='';
    trigger.textContent='Local themes';
    showVerse(null);
    if(prefs.on===false){description.textContent='Themes off on this device';return;}
    const vacation=prefs.from && prefs.to && day>=prefs.from && day<=prefs.to;
    const code=prefs.region||guess();
    const fallback=day.endsWith('-12-25')?'winter':/-(01-01|12-31)$/.test(day)?'lights':'';
    let local={};
    try {
      const offline=globalThis.MarianaCalendar;
      if(offline){
        const country=code.split('-')[0], globalDay=offline['']?.[day], here=offline[country]?.[day];
        local={theme:fallback || here?.[0] || globalDay?.[0],region:country,origin:prefs.region?'chosen':'device',
          verse:(fallback?globalDay:here||globalDay)?.[2],
          names:[...new Set((fallback?[globalDay,here]:[here,globalDay]).flatMap(entry=>entry?.[1]||[]))].slice(0,3),
          calendar:!!offline[country]};
      }else{
        const url='./occasion?day='+day+'&auto='+(prefs.region?'0':'1')+'&region='+encodeURIComponent(code);
        const response=await fetch(url,{credentials:'omit',referrerPolicy:'no-referrer',cache:'no-store',redirect:'error'});
        if(response.ok)local=await response.json();
      }
    }catch{}
    if(version!==revision)return;
    const opt=local.region||'Global';
    description.textContent=opt+' · '+({network:'Network country',chosen:'Your selection',device:'Browser region'}[local.origin]||'Offline')+
      (local.calendar?'':' · Basic calendar');
    if(vacation && !fallback){
      html.dataset.occasion='vacation';trigger.textContent='On vacation';
      showVerse(['The long way home has room for one more song.']);
    }else{
      html.dataset.occasion=local.theme||fallback;
      if(local.names?.length)trigger.textContent=local.names.join(' · ');
      else if(fallback)trigger.textContent=fallback==='winter'?'Christmas':day.endsWith('-01-01')?'New Year':"New Year's Eve";
      if(html.dataset.occasion)showVerse(local.verse);
    }
    trigger.title='Change regional decorations';
  }
  form.onsubmit=event=>{
    event.preventDefault();
    const code=region.value.trim().toUpperCase();
    if(code && !/^[A-Z]{2}(-[0-9A-Z]{1,4})?$/.test(code)){
      description.textContent='Enter a code such as IN or US-NY, or clear for Auto.';return;
    }
    if(Boolean(from.value)!==Boolean(to.value)||from.value>to.value){
      description.textContent='Choose both vacation dates in order.';return;
    }
    prefs={on:on.checked,region:code,from:from.value,to:to.value};
    try{localStorage.setItem(storage,JSON.stringify(prefs));}catch{}
    toggle(false);void refresh();
  };
  globalThis.MarianaRegion=true;
  void refresh();
  const midnight=()=>{if(lastDay!==iso(new Date()))void refresh();};
  setInterval(midnight,60000);
  document.addEventListener('visibilitychange',midnight);
})();
