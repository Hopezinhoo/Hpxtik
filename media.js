'use strict';
const media=(()=>{
 const maxBytes=125*1024*1024;
 let recent=null;
 const clean=(value)=>String(value||'HPX').replace(/[<>:"/\\|?*\x00-\x1f]+/g,' ').replace(/\s+/g,' ').trim().slice(0,92)||'HPX';
 function parse(raw){
  const address=raw.includes('://')?raw:'https://'+raw;
  const url=new URL(address);
  if(!['https:','http:'].includes(url.protocol)||url.port||url.username||url.password)throw Error('Link inválido.');
  const host=url.hostname.toLowerCase(),path=url.pathname.replace(/\/+$/,'');
  let id;
  if(['www.instagram.com','instagram.com','m.instagram.com'].includes(host)){
   const found=path.match(/^\/(?:[\w.]+\/)?(reels?|p|tv)\/([\w-]{5,32})$/);
   if(!found)throw Error('Use o endereço direto de um Reel ou de uma publicação pública do Instagram.');
   return {source:'instagram',id:found[2],url:'https://www.instagram.com/'+found[1].replace(/s$/,'')+'/'+found[2]+'/'};
  }
  if(['www.tiktok.com','tiktok.com','m.tiktok.com','vt.tiktok.com','vm.tiktok.com'].includes(host)){
   if(!/^\/(?:@[\w.-]+\/video\/\d{10,23}|(?:t\/)?[\w-]{5,30})$/.test(path))throw Error('Cole o endereço de um vídeo do TikTok.');
   return {source:'tiktok',url:'https://'+host+path+(path.includes('/video/')?'':'/')};
  }
  if(['youtube.com','www.youtube.com','music.youtube.com','m.youtube.com','youtu.be'].includes(host)){
   id=host==='youtu.be'?path.slice(1):path==='/watch'?url.searchParams.get('v'):path.match(/^\/(?:shorts|embed|live)\/([\w-]+)$/)?.[1];
   if(!/^[\w-]{11}$/.test(id||''))throw Error('Use um link de vídeo ou Short do YouTube.');
   return {source:'youtube',id,url:'https://www.youtube.com/watch?v='+id};
  }
  if(host==='open.spotify.com'){
   id=path.match(/^\/(?:intl-[\w-]+\/)?(?:embed\/)?track\/([a-zA-Z0-9]{22})$/)?.[1];
   if(!id)throw Error('Cole o link do Spotify de uma faixa individual.');
   return {source:'spotify',id,url:'https://open.spotify.com/track/'+id};
  }
  throw Error('Confira o link. Para o Spotify, use open.spotify.com/track/.');
 }
 function allowed(raw,domains){
  const u=new URL(raw);
  return u.protocol==='https:'&&!u.username&&!u.password&&!u.port&&domains.some(d=>u.hostname===d||u.hostname.endsWith('.'+d));
 }
 async function request(url,signal,options={}){
  const response=await fetch(url,{credentials:'omit',referrerPolicy:'no-referrer',signal,...options});
  if(!response.ok)throw Error('O serviço não respondeu à consulta. Tente de novo mais tarde.');
  return response;
 }
 async function video(url,domains,signal){
  if(!allowed(url,domains))throw Error('Endereço de mídia inválido.');
  const res=await request(url,signal);
  if(!allowed(res.url,domains))throw Error('Não consegui confirmar a origem do vídeo.');
  if(Number(res.headers.get('Content-Length'))>maxBytes)throw Error('O vídeo ultrapassa 125 MB.');
  const file=await res.blob();
  if(file.size>maxBytes)throw Error('O vídeo ultrapassa 125 MB.');
  const signature=await file.slice(4,8).text();
  if(signature!=='ftyp'||file.size<1000)throw Error('A publicação não retornou vídeo MP4.');
  return file.slice(0,file.size,'video/mp4');
 }
 async function verifyMedia(file,music,expected,signal){
  const bytes=new Uint8Array(await file.slice(0,12).arrayBuffer());
  const mp3=bytes[0]===255&&(bytes[1]&0xe0)===0xe0||String.fromCharCode(...bytes.slice(0,3))==='ID3';
  const mp4=String.fromCharCode(...bytes.slice(4,8))==='ftyp';
  if(file.size<1024||!(music?mp3:mp4))throw Error('O serviço não entregou o formato solicitado.');
  signal.throwIfAborted();
  const player=document.createElement(music?'audio':'video');
  const url=URL.createObjectURL(file);
  try{
   const actual=await new Promise((resolve,reject)=>{
    const fail=()=>reject(Error('Não consegui verificar a duração do arquivo.'));
    signal.addEventListener('abort',fail,{once:true});
    player.preload='metadata';
    player.onloadedmetadata=()=>resolve(player.duration);
    player.onerror=fail;
    player.src=url;
   });
   if(!Number.isFinite(actual)||!Number.isFinite(expected)||expected<=0||Math.abs(actual-expected)>Math.min(2.5,Math.max(music?0.55:1,expected*.012))){
    throw Error(music?'A duração não confere com a faixa completa. Nenhuma prévia foi salva.':'A duração não confere com o vídeo. Tente novamente.');
   }
  }finally{
   player.removeAttribute('src');
   player.load();
   URL.revokeObjectURL(url);
  }
 }
 async function fetchMedia(url,signal,stage,music){
  // Retry a stalled lookup or network failure once. Stop the lookup timer when streaming starts.
  for(let attempt=0;attempt<2;attempt++){
   signal.throwIfAborted();
   const controller=new AbortController();
   const stop=()=>controller.abort();
   signal.addEventListener('abort',stop,{once:true});
   const timeout=setTimeout(stop,attempt?90000:music?52000:35000);
   try{
    const response=await fetch(url,{signal:controller.signal,redirect:'error',credentials:'omit',referrerPolicy:'no-referrer'});
    clearTimeout(timeout);
    if(![502,503,504].includes(response.status)||attempt){
     if(response.status===413)throw Error('O arquivo ultrapassa 125 MB.');
     if(!response.ok)throw Error('Não foi possível obter o arquivo completo. Verifique o link ou tente novamente em alguns minutos.');
     stage(music?'Recebendo a música…':'Recebendo o vídeo…');
     const metadata=response.headers.get('X-HPX-Media');
     return {file:await response.blob(),metadata};
    }
    await response.body?.cancel();
   }catch(error){
    signal.throwIfAborted();
    if(attempt||(!controller.signal.aborted&&!(error instanceof TypeError))){
     if(controller.signal.aborted)throw Error('O serviço demorou demais. Tente novamente em alguns minutos.');
     throw error;
    }
   }finally{
    clearTimeout(timeout);
    signal.removeEventListener('abort',stop);
   }
   stage('O serviço demorou a responder. Tentando de novo…');
  }
 }
 async function fromApi(item,signal,stage){
  const music=item.source==='spotify';
  const base='https://hpx-midia-hopezinhoo.jazzygrape8192.chatgpt.site/v1/';
  const {file,metadata}=await fetchMedia(base+item.source+'/'+item.id,signal,stage,music);
  const details=JSON.parse(decodeURIComponent(metadata||'null'));
  if(details?.id!==item.id)throw Error('O serviço não confirmou a mídia solicitada.');
  if(file.size>maxBytes)throw Error('O arquivo ultrapassa 125 MB.');
  stage('Verificando duração…');
  await verifyMedia(file,music,details.duration,signal);
  const {title,by,duration,image}=details;
  return {...item,title,by,duration,image:allowed(image,['i.scdn.co','i.ytimg.com'])?image:null,file,saved:Date.now()};
 }
 async function resolve(item,signal,stage){
  if(recent && recent.url===item.url&&Date.now()-recent.saved<300000)return recent;
  recent=null;
  if(item.source==='youtube'||item.source==='spotify'){
   const result=await fromApi(item,signal,stage);
   signal.throwIfAborted();
   recent=result;
   return result;
  }
  let file,title,by,image,duration;
  if(item.source==='instagram'){
   const res=await request('https://api.downloadgram.org/media',signal,{method:'POST',body:new URLSearchParams({url:item.url})});
   // Only read links from the response. Never insert its HTML or execute it.
   const text=(await res.text()).replace(/\\x([0-9a-f]{2})/ig,(_,x)=>String.fromCharCode(parseInt(x,16)));
   const links=[...text.matchAll(/<a\b[^>]*\bhref="(https:\/\/cdn\.downloadgram\.org\/\?token=[^"\s]+)"/gi)];
   stage('Recebendo vídeo…');
   for(const match of links.slice(0,3)){
    try{file=await video(match[1].replace(/&amp;/g,'&'),['cdn.downloadgram.org','cdninstagram.com','fbcdn.net'],signal);break}
    catch(e){if(signal.aborted||e.message.includes('125 MB'))throw e}
   }
   title='Instagram - '+item.id;
  }else if(item.source==='tiktok'){
   const res=await request('https://www.tikwm.com/api/?url='+encodeURIComponent(item.url),signal);
   const data=(await res.json()).data;
   if(data?.play){
    stage('Recebendo vídeo…');
    file=await video(data.play,['tikwm.com','tiktokcdn.com','tiktokcdn-eu.com','tiktokcdn-us.com','tiktokv.com','tiktok.com'],signal);
    title=data.title||'TikTok';by=data.author?.unique_id;duration=data.duration;
    if(data.cover?.startsWith('https://'))image=data.cover;
   }
  }
  if(!file)throw Error('Não foi possível baixar o vídeo. Confira se a publicação é pública e contém vídeo.');
  recent={...item,title,by,image,duration,file,saved:Date.now()};
  return recent;
 }
 function convert(file,format,signal,stage){
  if(file.size>maxBytes)throw Error('Escolha um arquivo de até 125 MB.');
  signal.throwIfAborted();
  stage('Carregando conversor…');
  return new Promise((resolve,reject)=>{
   const worker=new Worker('./convert.js?v=1');
   const cancel=()=>finish(null,Error('Conversão cancelada.'));
   function finish(data,error){
    worker.terminate();
    signal.removeEventListener('abort',cancel);
    if(error)reject(error);else resolve(data);
   }
   worker.onmessage=({data})=>{
    if(data.stage)stage(data.stage);
    else if(data.error)finish(null,Error(data.error));
    else finish(new Blob([data.bytes],{type:format==='mp3'?'audio/mpeg':'video/mp4'}));
   };
   worker.onerror=()=>finish(null,Error('O dispositivo não conseguiu executar o conversor.'));
   signal.addEventListener('abort',cancel,{once:true});
   worker.postMessage({file,format});
  });
 }
 return {parse,resolve,convert,clean,maxBytes};
})();
