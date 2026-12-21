'use strict';
const $=id=>document.getElementById(id);
const el=(tag,text)=>{const item=document.createElement(tag); if(text!==undefined)item.textContent=text;return item};
const names={tiktok:'TikTok',instagram:'Instagram',youtube:'YouTube',spotify:'Spotify',local:'Arquivo'};
const tabs=[...document.querySelectorAll('[data-site]')];
const input=$('url'), file=$('file'), feedback=$('feedback'), popup=$('popup');
const choices=document.querySelector('.choices');
let current='tiktok', job=null, run=0, busy=false, link='', fileName='';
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
 $('types').textContent=name==='spotify'?'MP3 completo':'MP4 e MP3';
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
 ++run;job=null;loading(false);info();$('result').hidden=$('done').hidden=true;
 $('clear').hidden=!input.value;$('paste').hidden=!!input.value;choices.replaceChildren()
}
function actions(){
 const name=detect(input.value.trim());
 const audioOnly=name==='spotify'||(job?.formats?.length===1 && job.formats[0]==='mp3');
 $('audioBtn').hidden=!name||audioOnly||job?.formats?.join('')==='mp4';
 $('submit').firstElementChild.replaceWith(icon(name?'down':'search'));
 $('submit').lastElementChild.textContent=busy?'Aguarde…':!name?'Buscar':audioOnly?'Baixar MP3':'Baixar MP4';
}
$('audioBtn').onclick=()=>search('mp3');
function changed(){
 reset();
 const found=detect(input.value.trim());if(found)select(found);actions()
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
async function request(url,body){
 const opts=body===undefined?{}:{method:'POST',body,headers:{'X-HPX':'1'}};
 let r;
 try{r=await fetch(url,{...opts,signal:AbortSignal.timeout(body instanceof File?245000:25000)})}
 catch{throw Error('Falha de conexão com o servidor. Confira a rede e tente novamente.')}
 const data=await r.json().catch(()=>null);
 if(!r.ok||!data)throw Error(data?.detail||'O servidor não conseguiu processar o pedido.');
 return data
}
function clock(seconds){return (seconds>=3600?Math.floor(seconds/3600)+':':'')+String(Math.floor(seconds%3600/60)).padStart(2,'0')+':'+String(Math.floor(seconds%60)).padStart(2,'0')}
function showResult(j,pending=false){
 job=j;
 $('result').hidden=false;
 $('cover').replaceChildren(icon(j.source==='local'?'movie':j.source));
 if(j.image){
  const img=new Image();img.alt='';img.referrerPolicy='no-referrer';
  img.onload=()=>{if(job?.id===j.id)$('cover').replaceChildren(img)};img.src=j.image
 }
 $('title').textContent=j.source==='local'?fileName:j.title;
 const spotify=j.source==='spotify';
 $('by').textContent=[j.by,names[j.source],j.duration?clock(j.duration):'',j.formats.join('')==='mp4'?'Sem áudio':''].filter(Boolean).join(' · ');
 const origin=$('origin');
 origin.hidden=true;origin.removeAttribute('href');
 if(spotify && j.origin?.startsWith('https://soundcloud.com/')){
  origin.href=j.origin;origin.hidden=false
 }
 choices.replaceChildren();
 choices.hidden=j.source!=='local';
 if(pending)return;
 if(!j.formats.length){info('Não encontrei uma faixa completa com o mesmo título, artista e duração. Se você tem o áudio, use Converter arquivo.','notice');return}
 for(const f of j.formats){
  const button=el('button');
  button.append(icon(f==='mp4'?'movie':'sound'),f==='mp4'?'Vídeo MP4':'Áudio MP3');
  button.onclick=()=>{
   if(busy)return;
   for(const b of choices.children)b.classList.toggle('picked',b===button);
   processJob('/api/convert/'+j.id+'/'+f,'',true)
  };
  choices.append(button)
 }
}
async function processJob(url,body,convert=false,preferred=null){
 const n=++run;
 loading(true);$('done').hidden=true;
 info(convert?'Preparando arquivo…':body instanceof File?'Enviando arquivo…':'Consultando '+names[current]+'…','working');
 try{
  let j=await request(url,body);
  let delay=550;
  while(n===run && !['ready','done','error'].includes(j.state)){
   if(j.source==='spotify' && j.title && !convert && job?.id!==j.id)showResult(j,true);
   if(j.state==='matching')info('Procurando a música completa…','working');
   if(j.state==='checking')info(j.source==='spotify'?'Conferindo a duração do áudio…':'Procurando o vídeo…','working');
   if(j.state==='fetch')info('Carregando mídia…','working');
   if(j.state==='convert')info('Convertendo para '+j.format.toUpperCase()+'…','working');
   await new Promise(r=>setTimeout(r,delay));
   if(n!==run)return;
   delay=Math.min(2000,delay+160);j=await request('/api/status/'+j.id);
  }
  if(n!==run)return;
  if(j.state==='error')throw Error(j.error);
  info();
  if(!convert){
   showResult(j);
   if(preferred && j.formats.length){
    const index=j.formats.indexOf(preferred);
    if(index===-1){info('Esse formato não está disponível para esta mídia.');return}
    loading(false);choices.children[index].click()
   }
   return
  }
  $('done').hidden=false;
  $('size').textContent=j.format.toUpperCase()+' pronto · '+(j.size/1e6).toLocaleString('pt-BR',{maximumFractionDigits:2})+' MB';
  $('save').href='/api/download/'+j.id+'/'+j.format;
  remember(j);
  $('save').click();
  $('save').focus({preventScroll:true});
  $('done').scrollIntoView({block:'nearest',behavior:'smooth'})
 }catch(err){if(n===run)info(err.message)}
 finally{if(n===run)loading(false)}
}
$('form').onsubmit=e=>{e.preventDefault();search()};
function search(preferred=null){
 if(busy)return;
 if(job && input.value.trim()===link && !$('result').hidden && job.formats?.length){
  const idx=job.formats.indexOf(preferred||job.formats[0]);
  if(idx>=0){choices.children[idx]?.click();return}
 }
 link=input.value.trim();
 const match=link.match(/https?:\/\/[^\s]+/i);
 if(match&&match[0]!==link){link=match[0];input.value=link}
 const name=detect(link);
 reset();
 if(!name){input.focus();info(link?'Use um link válido do TikTok, Instagram, YouTube ou Spotify.':'Cole um link para começar.');return}
 select(name);actions();preferred??=name==='spotify'?'mp3':'mp4';processJob('/api/search',JSON.stringify({url:link}),false,preferred)
};
$('local').onclick=()=>file.click();
file.onchange=()=>{
 const item=file.files[0];if(!item)return;
 file.value='';input.value='';reset();
 if(item.size>250*1024*1024){info('Escolha um arquivo de até 250 MB.');return}
 fileName=item.name;processJob('/api/file',item)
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
