'use strict';
const $=id=>document.getElementById(id);
const el=(tag,text)=>{const item=document.createElement(tag); if(text!==undefined)item.textContent=text;return item};
const names={tiktok:'TikTok',instagram:'Instagram',youtube:'YouTube',spotify:'Spotify',local:'Arquivo'};
const tabs=[...document.querySelectorAll('[data-site]')];
const input=$('url'), file=$('file'), feedback=$('feedback'), popup=$('popup');
const choices=document.querySelector('.choices');
let current='tiktok',job=null,active=null,busy=false,link='',objectUrl=null;
function icon(name){
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
 const use=document.createElementNS(svg.namespaceURI,'use');
 use.setAttribute('href','#'+name);svg.append(use);svg.setAttribute('aria-hidden','true');return svg
}
function detect(s){
 try{
  const host=new URL(s.includes('://')?s:'https://'+s).hostname.toLowerCase();
  if(host==='youtu.be'||/(^|\.)youtube\.com$/.test(host))return 'youtube';
  if(/(^|\.)instagram\.com$/.test(host))return 'instagram';
  if(/(^|\.)tiktok\.com$/.test(host))return 'tiktok';
  if(/(^|\.)spotify\.(com|link)$/.test(host)||host==='spotify.app.link')return 'spotify';
 }catch{}
 return null
}
function select(name){
 current=name;
 for(const button of tabs)button.setAttribute('aria-pressed',String(button.dataset.site===name));
 input.placeholder='Cole o link do '+names[name]+' aqui';
 $('types').textContent=name==='spotify'?'MP3 · site externo':name==='youtube'?'MP4 e MP3 · site externo':'MP4 e MP3';
 $('hint').firstElementChild.replaceWith(icon(name==='spotify'?'sound':'movie'));
}
function info(text='',state='error'){
 feedback.className=state;feedback.textContent=text;feedback.hidden=!text
}
function loading(enabled){
 busy=enabled;
 $('submit').disabled=enabled;$('local').disabled=enabled;
 $('audioBtn').disabled=enabled;
 actions();
 for(const b of choices.children)b.disabled=enabled
}
function reset(){
 active?.abort();active=null;
 if(objectUrl){URL.revokeObjectURL(objectUrl);objectUrl=null}
 $('save').removeAttribute('href');job=null;loading(false);info();$('result').hidden=$('done').hidden=true;
 $('clear').hidden=!input.value;$('paste').hidden=!!input.value;choices.replaceChildren()
}
function actions(){
 const name=detect(extract(input.value));
 const away=name==='youtube'||name==='spotify';
 $('audioBtn').hidden=!name||away;
 $('submit').firstElementChild.replaceWith(icon(name?'down':'search'));
 $('submit').lastElementChild.textContent=busy?'Aguarde…':!name?'Buscar':name==='spotify'?'Continuar no Spowload ↗':name==='youtube'?'Continuar no Yout ↗':'Baixar MP4';
}
function extract(value){return value.trim().match(/https?:\/\/[^\s]+/i)?.[0]||value.trim()}
$('audioBtn').onclick=()=>search('mp3');
function changed(){
 reset();
 const found=detect(extract(input.value));if(found)select(found);actions()
}
input.oninput=changed;
for(const b of tabs)b.onclick=()=>{
 if(current!==b.dataset.site){input.value='';reset();select(b.dataset.site)}
 input.focus()
};
$('clear').onclick=()=>{input.value='';changed();input.focus()};
$('paste').onclick=async()=>{
 try{
  const text=await navigator.clipboard.readText();
  if(!text.trim())throw Error();
  input.value=(text.match(/https?:\/\/[^\s]+/i)||[text.trim()])[0];changed();input.focus()
 }catch{input.focus();info('Cole o link no campo com Ctrl + V ou toque e segure para colar.','notice')}
};
const historyKey='hpx.recent';
function recent(){
 try{return JSON.parse(localStorage.getItem(historyKey)||'[]').filter(x=>x&&detect(x.url)===x.source).slice(0,12)}catch{return []}
}
function remember(j){
 if(j.source==='local')return;
 try{localStorage.setItem(historyKey,JSON.stringify([{title:j.title,url:link,source:j.source,format:j.format},...recent().filter(x=>x.url!==link)].slice(0,12)))}catch{}
}
function clock(seconds){return (seconds>=3600?Math.floor(seconds/3600)+':':'')+String(Math.floor(seconds%3600/60)).padStart(2,'0')+':'+String(Math.floor(seconds%60)).padStart(2,'0')}

function showResult(item){
 job=item;
 $('result').hidden=false;
 $('cover').replaceChildren(icon(item.source==='local'?'movie':item.source));
 if(item.image){
  const img=new Image();img.alt='';img.referrerPolicy='no-referrer';
  img.onload=()=>{if(job===item)$('cover').replaceChildren(img)};img.src=item.image
 }
 $('title').textContent=item.title;
 $('by').textContent=[item.by,names[item.source],item.duration?clock(item.duration):''].filter(Boolean).join(' · ');
 choices.replaceChildren();
 if(item.source==='local'){
  for(const fmt of item.formats){
   const btn=el('button');
   btn.append(icon(fmt==='mp4'?'movie':'sound'),fmt==='mp4'?'Vídeo MP4':'Áudio MP3');
   btn.onclick=()=>{if(!busy)download(item,fmt)};
   choices.append(btn)
  }
 }
}
async function download(item,format){
 const ctl=new AbortController();active=ctl;
 const stage=msg=>{if(active===ctl)info(msg,'working')};
 const timer=setTimeout(()=>ctl.abort(),item.source==='local'?600000:240000);
 $('done').hidden=true;
 loading(true);
 try{
  if(item.source!=='local'){
   stage('Consultando '+names[item.source]+'…');
   item=await media.resolve(item,ctl.signal,stage);
   if(active!==ctl)return;
   showResult(item)
  }
  const file=format==='mp4'&&item.source!=='local'?item.file:await media.convert(item.file,format,ctl.signal,stage);
  if(active!==ctl)return;
  ctl.signal.throwIfAborted();
  if(objectUrl)URL.revokeObjectURL(objectUrl);
  objectUrl=URL.createObjectURL(file);
  const save=$('save');
  save.href=objectUrl;save.download=media.clean(item.title)+'.'+format;
  $('size').textContent=format.toUpperCase()+' pronto · '+(file.size/1e6).toLocaleString('pt-BR',{maximumFractionDigits:2})+' MB';
  $('done').hidden=false;info();remember({...item,format});
  save.click();$('done').scrollIntoView({block:'nearest',behavior:'smooth'})
 }catch(e){
  if(active===ctl)info(ctl.signal.aborted?'A operação demorou demais. Tente novamente.':e instanceof TypeError?'Não foi possível receber a mídia. Confira a rede ou tente outro link público.':e.message)
 }finally{
  clearTimeout(timer);
  if(active===ctl){active=null;loading(false)}
 }
}
$('form').onsubmit=e=>{e.preventDefault();search()};
function search(preferred='mp4'){
 if(busy)return;
 const value=extract(input.value);
 input.value=value;reset();
 if(!detect(value)){input.focus();info(value?'Use um link do TikTok, Instagram, YouTube ou Spotify.':'Cole um link para começar.');return}
 try{
  const item=media.parse(value);
  link=item.url;select(item.source);
  if(item.external){
   const a=el('a');a.href=item.external;a.target='_blank';a.rel='noopener noreferrer';
   a.click();
   info('Conclua o download na outra aba. Se ela não abrir, use o link abaixo.','notice');
   a.textContent='Abrir novamente ↗';a.className='away';feedback.append(a);return
  }
  download(item,preferred)
 }catch(err){info(err.message)}
}
$('local').onclick=()=>file.click();
file.onchange=()=>{
 const item=file.files[0];if(!item)return;
 file.value='';input.value='';reset();
 if(item.size>media.maxBytes){info('Escolha um arquivo de até 125 MB.');return}
 showResult({source:'local',file:item,title:item.name.replace(/\.[^.]+$/,'')||'HPX',formats:item.type.startsWith('audio/')?['mp3']:['mp4','mp3']})
};
function modal(name,id){
 $('heading').textContent=name;$('content').replaceChildren($(id).content.cloneNode(true));popup.showModal()
}
$('how').onclick=()=>modal('Como funciona','instructions');
$('privacy').onclick=()=>modal('Privacidade e uso','terms');
$('close').onclick=()=>popup.close();
popup.onclick=e=>{
 if(e.target===popup){const r=popup.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)popup.close()}};
$('recent').onclick=()=>{
 $('heading').textContent='Histórico';
 const list=recent(),box=$('content');box.replaceChildren();
 if(!list.length)box.append(el('p','O histórico está vazio. Os links preparados neste navegador aparecerão aqui.'));
 for(const it of list){
  const button=el('button'),text=el('span');
  button.className='entry';text.append(el('strong',it.title),el('small',names[it.source]+' · '+it.format.toUpperCase()+' · Buscar novamente'));
  button.append(icon(it.source),text,icon('chev'));box.append(button);
  button.onclick=()=>{popup.close();input.value=it.url;changed();search(it.format)}
 }
 if(list.length){
  const b=el('button','Limpar histórico');b.id='erase';
  b.onclick=()=>{localStorage.removeItem(historyKey);$('recent').click()};box.append(b)
 }
 popup.showModal()
};
for(let k=0;k<13;k++){
 const p=el('i');p.style.left=((k*39)%99)+'%';p.style.animationDelay=-(k*1.78)+'s';p.style.animationDuration=(9+(k%7))+'s';$('petals').append(p)
}
