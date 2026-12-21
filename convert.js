'use strict';
// Single-threaded build works without SharedArrayBuffer on GitHub Pages.
const files={
 js:'sha256-smarW5UlVYgd1jEGY5hplKGCrLK3/yXPEKJfejesKyE=',
 wasm:'sha256-n1eUelvVMNjwDFs/LLKjSS+qfl2CMxU0LWqGVtCmt7c='
};
async function corePart(ext){
 for(const cdn of ['https://cdn.jsdelivr.net/npm/','https://unpkg.com/']){
  try{
   const response=await fetch(cdn+'@ffmpeg/core@0.12.10/dist/umd/ffmpeg-core.'+ext,
    {integrity:files[ext],credentials:'omit',referrerPolicy:'no-referrer',signal:AbortSignal.timeout(90000)});
   if(response.ok)return await response.arrayBuffer();
  }catch{}
 }
 throw Error('Não consegui carregar o conversor. Confira a conexão e tente novamente.');
}
self.onmessage=async ({data:{file,format}})=>{
 try{
  const [js,wasmBinary]=await Promise.all([corePart('js'),corePart('wasm')]);
  const lib=URL.createObjectURL(new Blob([js],{type:'application/javascript'}));
  try{importScripts(lib)}finally{URL.revokeObjectURL(lib)}
  const core=await createFFmpegCore({wasmBinary});
  const name='result.'+format;
  postMessage({stage:'Convertendo para '+format.toUpperCase()+'…'});
  core.FS.writeFile('input',new Uint8Array(await file.arrayBuffer()));
  const args=['-nostdin','-v','error','-protocol_whitelist','file','-format_whitelist','mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,mp3,aac,ogg,wav,flac,avi','-i','input','-map_metadata','-1','-sn','-dn'];
  if(format==='mp3')args.push('-map','0:a:0','-vn','-c:a','libmp3lame','-b:a','192k','-ar','44100','-ac','2');
  else args.push('-map','0:v:0','-map','0:a:0?','-c:v','libx264','-pix_fmt','yuv420p','-preset','ultrafast','-crf','22','-vf','scale=trunc(iw/2)*2:trunc(ih/2)*2','-c:a','aac','-b:a','160k','-movflags','+faststart');
  const code=core.exec(...args,name);
  if(code!==0)throw Error(format==='mp3'?'Não consegui extrair o áudio. Confira se há som no vídeo.':'Não consegui converter esse arquivo para MP4.');
  const bytes=core.FS.readFile(name);
  if(!bytes.length)throw Error('O arquivo convertido ficou vazio.');
  postMessage({bytes},[bytes.buffer]);
 }catch(e){postMessage({error:e.message||'Falha na conversão.'})}
};
