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
   return {source:'youtube',id,url:'https://www.youtube.com/watch?v='+id,external:'https://yout.com/video/'+id+'/'};
  }
  if(host==='open.spotify.com'){
   id=path.match(/^\/(?:intl-[\w-]+\/)?(?:embed\/)?track\/([a-zA-Z0-9]{22})$/)?.[1];
   if(!id)throw Error('Cole o link do Spotify de uma faixa individual.');
   return {source:'spotify',id,url:'https://open.spotify.com/track/'+id,external:'https://spowload.cc/spotify/track-'+id};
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
 async function resolve(item,signal,stage){
  if(recent && recent.url===item.url&&Date.now()-recent.saved<300000)return recent;
  recent=null;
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
