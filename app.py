"""HPX. Single-process ASGI service. Temporary media is removed after use."""
import unicodedata, html
import asyncio, json, os, re, secrets, shutil, signal, ssl, sys, tempfile, time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import parse_qs, urlsplit, urljoin
import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

BASE = Path(__file__).resolve().parent
STATIC = BASE / 'static'
LIMIT = 250 * 1024 * 1024
SECONDS = 3600
CACHE = tempfile.TemporaryDirectory(prefix='hpx-')
ROOT = Path(CACHE.name)
JOBS = {}
ACTIVE = set()
SLOTS = asyncio.Semaphore(2)
CA = ssl.create_default_context()
PYENV = dict(os.environ, PYTHONPATH=str(BASE / '.deps'))
PYENV.pop('COBALT_API_KEY',None)
YTDLP = [sys.executable, '-m', 'yt_dlp', '--ignore-config', '--compat-options', 'no-certifi',
         '--no-playlist', '--no-cache-dir','--no-warnings','--no-progress','--no-color',
         '--socket-timeout','12','--extractor-retries','1','--retries','1',
         '--js-runtimes','node','--max-filesize',str(LIMIT)]
class Problem(Exception): pass
SNAP_ENABLED = os.environ.get('HPX_SNAPINSTA','1')=='1'
SNAP_COUNTER = BASE/'.state'/'snap-count.json'

def reserve_snap():
    # One worker. Reserve before I/O, and never retry automatically.
    today=time.strftime('%Y-%m-%d',time.gmtime())
    try:
        SNAP_COUNTER.parent.mkdir(exist_ok=True)
        counters=json.loads(SNAP_COUNTER.read_text()) if SNAP_COUNTER.exists() else {}
        used=counters.get(today,0)
        if used>=3:
            raise Problem('A busca direta falhou e o limite diário de buscas alternativas foi atingido. Tente amanhã ou use Converter arquivo.')
        tmp=SNAP_COUNTER.with_suffix('.tmp')
        tmp.write_text(json.dumps({today:used+1}))
        tmp.replace(SNAP_COUNTER)
    except (ValueError,OSError,TypeError,AttributeError):
        raise Problem('A busca alternativa está indisponível no momento.')

def check(address):
    try:
        u = urlsplit(address)
        if (u.scheme != 'https' or not u.hostname or u.username is not None or
                u.port not in (None,443) or re.search(r'[\s\\\x00-\x1f]',address)):
            raise ValueError()
        return u
    except ValueError:
        raise Problem('Use um link HTTPS válido de uma das quatro plataformas.')

def parse(raw):
    raw = raw.strip()
    if '://' not in raw: raw = 'https://' + raw
    u = check(raw)
    host, path = u.hostname, u.path.rstrip('/')
    if host in ('youtube.com','www.youtube.com','music.youtube.com','m.youtube.com','youtu.be'):
        key = (parse_qs(u.query).get('v') or [''])[0] if path == '/watch' else ''
        if host == 'youtu.be' or path.startswith(('/shorts/','/live/','/embed/')):
            key = path.split('/')[-1]
        if re.fullmatch('[A-Za-z0-9_-]{11}',key):
            return 'youtube','https://www.youtube.com/watch?v='+key
        raise Problem('Cole o link de um vídeo ou Short do YouTube.')
    if host in ('www.instagram.com','instagram.com','m.instagram.com'):
        if re.fullmatch(r'/share/(?:reel/)?[A-Za-z0-9_-]{5,48}',path):
            return 'instagram','https://www.instagram.com'+path+'/'
        m = re.fullmatch(r'/(?:[\w.]+/)?(reels?|p|tv)/([\w-]{5,32})',path)
        if m: return 'instagram','https://www.instagram.com/'+m[1].rstrip('s')+'/'+m[2]+'/'
        raise Problem('Cole um link de um Reel ou de uma publicação com vídeo.')
    if host in ('www.tiktok.com','tiktok.com','m.tiktok.com','vt.tiktok.com','vm.tiktok.com'):
        if re.fullmatch(r'/@[\w.-]+/video/\d{10,23}',path):
            return 'tiktok','https://www.tiktok.com'+path
        if re.fullmatch(r'/(?:t/)?[A-Za-z0-9_-]{5,30}',path):
            return 'tiktok','https://'+host+path+'/'
        raise Problem('Cole o link de um vídeo do TikTok.')
    if host in ('open.spotify.com','spotify.link','spotify.app.link'):
        if host != 'open.spotify.com' and re.fullmatch('/[A-Za-z0-9_-]{5,48}',path):
            return 'spotify','https://'+host+path
        m = re.fullmatch(r'/(?:intl-[\w-]+/)?(?:embed/)?track/([a-zA-Z0-9]{22})',path)
        if m: return 'spotify','https://open.spotify.com/track/'+m[1]
        raise Problem('No Spotify, use o link de uma faixa, sem álbum ou playlist.')
    raise Problem('Cole um link do TikTok, Instagram, YouTube ou Spotify.')

async def run(args, timeout, wd):
    proc=await asyncio.create_subprocess_exec(*args,stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,start_new_session=True,cwd=wd,env=PYENV)
    try:
        data, err=await asyncio.wait_for(proc.communicate(),timeout)
    finally:
        if proc.returncode is None:
            try: os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError: pass
            await proc.wait()
    if proc.returncode:
        msg=err.decode(errors='replace').lower()
        if 'proxy' in msg or '403 forbidden' in msg:
            raise Problem('A rede ou a plataforma bloqueou esse acesso. Tente outro link ou converta um arquivo do aparelho.')
        if 'login' in msg or 'sign in' in msg or 'private' in msg:
            raise Problem('Esta mídia exige login ou está restrita. Tente uma publicação pública.')
        if 'ffmpeg' in args[0] or 'ffprobe' in args[0]:
            raise Problem('Arquivo incompatível ou incompleto. Verifique se o vídeo ou áudio pode ser reproduzido.')
        raise Problem('A plataforma não disponibilizou a mídia. Confira se a publicação está pública e tente novamente.')
    return data

async def resolve_short(client,source,url):
    for i in range(4):
        if source=='tiktok' and '/video/' in url or source=='spotify' and '/track/' in url: break
        if source=='instagram' and '/share/' not in url:break
        async with client.stream('GET',url) as res:
            if not res.is_redirect: break
            kind,url=parse(urljoin(url,res.headers['location']))
            if source!=kind: raise Problem('Redirecionamento inválido.')
    return url

# A Spotify URL supplies metadata only. Never select a short sample or a cover.
def norm(text):
    return ' '.join(re.findall(r'[^\W_]+',unicodedata.normalize('NFKC',text or '').casefold()))

def duration_ok(actual, expected):
    if not expected or not actual or actual < 1: return False
    return abs(actual-expected) <= min(2.5,max(.55,expected*.012))

def matches(track, artist, title, expected):
    if not duration_ok(track.get('duration'),expected): return False
    # Keep qualifiers such as 'slowed', 'live' and 'remix' in comparisons.
    label=track.get('title') or ''
    label=re.sub(r'(?i)\s*[\[(](?:prod\.?\s+[^)\]]*|official audio|official video)[\])]\s*$', '',label)
    author=norm(artist)
    if norm(track.get('uploader')) not in (author,author+' topic') or not author: return False
    return bool(norm(title)) and norm(label) in (norm(title),author+' '+norm(title))

async def spowload(job,client,entity):
    # Use only the track ID, not the link's sharing parameters.
    key=job['url'].rstrip('/').split('/')[-1]
    if not re.fullmatch(r'[a-zA-Z0-9]{22}',key):return False
    base='https://spowload.cc'
    job['state']='matching'
    async with asyncio.timeout(85):
        page=await client.get(base+'/spotify/track-'+key)
        text=page.raise_for_status().text
        match=re.search(r'let urldata\s*=\s*("(?:\\.|[^"\\])*")\s*;',text)
        csrf=re.search(r'<meta name="csrf-token" content="([^"]+)"',text)
        if not match or not csrf:return False
        track=json.loads(json.loads(match[1]))
        if track.get('id')!=key or track.get('type')!='track':return False
        artists=track['artists']
        title=track['name']
        expected=track['duration_ms']/1000
        if not 0<expected<=SECONDS or not title or not artists:return False
        if entity and (not duration_ok(expected,entity['duration']/1000)
                       or norm(entity.get('title') or entity['name'])!=norm(title)
                       or norm(entity['artists'][0]['name'])!=norm(artists[0]['name'])):return False
        cover=track['album']['images'][0]['url']
        if check(cover).hostname!='i.scdn.co':return False
        job.update(title=title[:180],by=', '.join(x['name'] for x in artists)[:220],
                   duration=expected,image=cover,formats=[])
        res=await client.post(base+'/convert',headers={'X-CSRF-TOKEN':csrf[1],'Referer':str(page.url)},
                              json={'urls':track['external_urls']['spotify'],'cover':cover},timeout=25)
        info=res.raise_for_status().json()
        url=info.get('url')
        task=info.get('task_id') or info.get('taskId')
        if not url and task and re.fullmatch(r'[\w-]{1,120}',str(task)):
            for _ in range(14):
                await asyncio.sleep(2)
                res=await client.get(base+'/tasks/'+str(task))
                data=res.raise_for_status().json().get('data') or {}
                if data.get('status')=='failed':return False
                url=(data.get('result') or {}).get('download_url') or data.get('download_url') or data.get('url')
                if url:break
        if not isinstance(url,str) or check(url).hostname!='rapid.dlapi.app':return False
        if not urlsplit(url).path.startswith('/download/tracks/'):return False
        job['state']='fetch'
        with tempfile.TemporaryDirectory(dir=job['dir']) as tmp:
            path=Path(tmp)/'track'
            await external(url,path,'spowload')
            job['state']='checking'
            streams,dur=await probe(path)
            if 'audio' not in streams or not duration_ok(dur,expected):return False
            tags=json.loads(await run(['ffprobe',*SAFE,'-show_entries','format_tags=artist,title',
                                  '-of','json',str(path)],10,tmp)).get('format',{}).get('tags',{})
            tags={k.lower():v for k,v in tags.items()}
            if tags.get('title') and norm(tags['title'])!=norm(title):return False
            if tags.get('artist') and norm(artists[0]['name']) not in norm(tags['artist']):return False
            path.replace(job['dir']/'original')
        job.update(provider='Spowload',formats=['mp3'],duration=dur)
        return True

async def spotify_track(job,client):
    url=await resolve_short(client,'spotify',job['url'])
    if '/track/' not in url:raise Problem('Use o link open.spotify.com/track da música.')
    job['url']=url
    entity=None
    try:
        res=await client.get(url.replace('/track/','/embed/track/'))
        m=re.search(r'<script[^>]+id="__NEXT_DATA__"[^>]*>(.*?)</script>',res.raise_for_status().text,re.S)
        if m:
            entity=json.loads(m[1])['props']['pageProps']['state']['data']['entity']
    except (httpx.HTTPError,ValueError,KeyError,TypeError):pass
    try:
        if await spowload(job,client,entity):return
    except (Problem,httpx.HTTPError,TimeoutError,ValueError,KeyError,IndexError,TypeError,AttributeError):pass
    if not entity:raise Problem('Não consegui identificar a faixa. Confira o link do Spotify.')
    await locate_song(job,entity)

async def locate_song(job, entity):
    artist=entity['artists'][0]['name']
    title=entity.get('title') or entity.get('name')
    seconds=(entity.get('duration') or 0)/1000
    if not 0<seconds<=SECONDS:raise Problem('A duração da música não pôde ser validada ou passa de 60 minutos.')
    pictures=entity.get('visualIdentity',{}).get('image') or []
    job.update(state='matching',title=title[:180],by=', '.join(x['name'] for x in entity['artists']),
               duration=seconds,image=pictures[0]['url'] if pictures else '',formats=[])
    query=(artist+' '+title).strip()[:170]
    try:
        output=await run(YTDLP+['--flat-playlist','--dump-single-json','--','scsearch12:'+query],46,job['dir'])
        entries=json.loads(output).get('entries') or []
    except (Problem,ValueError,TimeoutError):
        raise Problem('Não foi possível consultar o catálogo do SoundCloud agora. Tente novamente.')
    candidates=[]
    for entry in entries:
        if not entry or not matches(entry,artist,title,seconds):continue
        url=entry.get('webpage_url','')
        if re.fullmatch(r'https://soundcloud\.com/[a-zA-Z0-9_-]+/[a-zA-Z0-9_-]+',url):
            candidates.append((abs(entry['duration']-seconds),url))
    for _, url in sorted(candidates)[:2]:
        job['state']='checking'
        try:
            # Verify actual file length, not just the duration advertised in search.
            with tempfile.TemporaryDirectory(dir=job['dir']) as tmp:
                await run(YTDLP+['--abort-on-unavailable-fragments','--fragment-retries','1',
                     '-N','4','-f','ba/b','-o','track.%(ext)s','--',url],180,tmp)
                path=next((p for p in Path(tmp).glob('track.*') if p.suffix in
                           ('.mp3','.m4a','.opus','.ogg','.webm','.flac','.wav')),None)
                if not path:continue
                streams,actual=await probe(path)
                if 'audio' not in streams or not duration_ok(actual,seconds):continue
                path.replace(job['dir']/'original')
            job.update(provider='SoundCloud',origin=url,duration=actual,formats=['mp3'])
            return
        except (Problem,TimeoutError,ValueError):
            continue
    if candidates:
        raise Problem('Encontrei a faixa, mas não consegui validar o áudio inteiro. Tente de novo ou use Converter arquivo.')

def ig_candidates(text):
    # Read public embed JSON, including the escaped JSON string inside the HTML.
    text=html.unescape(text).replace(r'\"','"')
    for raw in re.findall(r'"video_url"\s*:\s*"([^"]+)"',text):
        try:
            # Escaped inside a JSON string, slashes may carry three backslashes.
            raw=re.sub(r'\\+(?=/|u[0-9a-fA-F]{4})',lambda _:chr(92),raw)
            url=json.loads('"'+raw+'"')
            host=check(url).hostname
            if host.endswith(('.cdninstagram.com','.fbcdn.net')):yield url
        except (ValueError,Problem):continue

async def ig_public(job,client):
    key=job['url'].rstrip('/').split('/')[-1]
    if not re.fullmatch(r'[\w-]{5,32}',key):raise Problem('Link do Instagram inválido.')
    base='https://www.instagram.com/p/'+key+'/'
    job['state']='checking'
    meta={}
    try:
        res=await client.get('https://i.instagram.com/api/v1/oembed/',params={'url':base})
        if res.status_code in (200,404):meta=res.json()
    except (httpx.HTTPError,ValueError):pass
    for suffix in ('embed/captioned/','embed/',''):
        try:
            response=await client.get(base+suffix)
            if response.status_code!=200:continue
            page=response.text
            if ('link to this photo or video may be broken' in page.lower() and
                    meta.get('message')=='No Media Match'):
                raise Problem('O Instagram não encontrou este Reel no acesso público. Confira o link em uma janela sem login ou envie o vídeo em Converter arquivo.')
            for url in dict.fromkeys(ig_candidates(page)):
                with tempfile.TemporaryDirectory(dir=job['dir']) as tmp:
                    path=Path(tmp)/'item'
                    try:
                        await external(url,path,'instagram')
                        streams,dur=await probe(path)
                    except (Problem,httpx.HTTPError):continue
                    if 'video' not in streams:continue
                    path.replace(job['dir']/'original')
                    job.update(title=(meta.get('title') or 'Reel do Instagram')[:180],by=meta.get('author_name',''),
                          duration=dur,image=meta.get('thumbnail_url',''),provider='Instagram',
                          formats=['mp4','mp3'] if 'audio' in streams else ['mp4'])
                    return
        except httpx.HTTPError:continue
    raise Problem('O Instagram não liberou o vídeo dessa publicação. Confira se ela abre sem login e se contém vídeo.')

def gram_links(body):
    # Extract only HTTPS download links from the response. Never run remote JS.
    markup=re.sub(r'\\x([0-9a-fA-F]{2})',lambda m:chr(int(m[1],16)),body)
    for match in re.finditer(r'<a\b[^>]*\bhref="(https://cdn\.downloadgram\.org/\?token=[^"\s]+)"',markup,re.I):
        yield html.unescape(match[1])

async def downloadgram(job,client):
    job['state']='checking'
    async with asyncio.timeout(55):
        response=await client.post('https://api.downloadgram.org/media',data={'url':job['url']},
                                   follow_redirects=False, timeout=18)
        response.raise_for_status()
        for url in list(dict.fromkeys(gram_links(response.text)))[:3]:
            with tempfile.TemporaryDirectory(dir=job['dir']) as tmp:
                path=Path(tmp)/'clip'
                try:
                    job['state']='fetch'
                    await external(url,path,'downloadgram')
                    streams,dur=await probe(path)
                except (Problem,httpx.HTTPError,ValueError):continue
                if 'video' not in streams:continue
                path.replace(job['dir']/'original')
                job.update(title='Instagram - '+job['url'].rstrip('/').split('/')[-1],
                    by='',image='',duration=dur,provider='DownloadGram',
                    formats=['mp4','mp3'] if 'audio' in streams else ['mp4'])
                return True
    return False

def snap_available(job):
    return (SNAP_ENABLED and job['source']=='instagram'
            and bool(re.fullmatch(r'https://www\.instagram\.com/(?:reel|p|tv)/[\w-]{5,32}/',job['url'])))

async def snap_video(job,client):
    # Only the canonical Instagram URL is submitted to the free form.
    key=job['url'].rstrip('/').split('/')[-1]
    path=job['dir']/'original'
    reserve_snap()
    job['state']='checking'
    try:
        res=await client.post('https://snapinsta.com.br/api/download.php',json={'url':job['url']},
                              follow_redirects=False,timeout=35)
        if res.status_code==429:raise Problem('O limite de consultas foi atingido. Tente mais tarde.')
        if res.status_code==400:raise Problem('Não foi possível acessar esse vídeo. Confira se ele é público.')
        data=res.raise_for_status().json()
    except (httpx.HTTPError,ValueError):
        raise Problem('Não foi possível concluir a busca. Tente mais tarde.')
    if not isinstance(data,dict) or data.get('status') is not True or not isinstance(data.get('media'),list):
        raise Problem('Nenhuma mídia disponível para este link.')
    for item in data['media']:
        if not isinstance(item,dict) or not str(item.get('fileType')).startswith('video/'):continue
        url=item.get('url')
        if not isinstance(url,str):continue
        job['state']='fetch'
        with tempfile.TemporaryDirectory(dir=job['dir']) as tmp:
            candidate=Path(tmp)/'media'
            await external(url,candidate,'instagram')
            streams,duration=await probe(candidate)
            if 'video' not in streams:raise Problem('O arquivo recebido não contém vídeo.')
            candidate.replace(path)
        job.update(provider='SnapInsta',title='Instagram - '+key,by='',image='',duration=duration,
                   formats=['mp4','mp3'] if 'audio' in streams else ['mp4'])
        return
    raise Problem('Não encontrei vídeo nesta publicação.')

# Optional Cobalt v11 API. Only use the operator's own server. No external
# redirect is followed, and API credentials are sent only to its root.
async def cobalt(job,client):
    api=os.environ.get('COBALT_API_URL','').rstrip('/')
    if not api:return False
    u=urlsplit(api)
    if u.scheme!='https' and not (u.scheme=='http' and u.hostname in ('localhost','127.0.0.1','cobalt')):return False
    headers={'Accept':'application/json','Content-Type':'application/json'}
    key=os.environ.get('COBALT_API_KEY')
    if key:headers['Authorization']='Api-Key '+key
    try:
        job['state']='checking'
        r=await client.post(api+'/',json={'url':job['url'],'downloadMode':'auto','alwaysProxy':True,
            'localProcessing':'disabled','videoQuality':'720','youtubeVideoCodec':'h264'},headers=headers,timeout=38)
        result=r.raise_for_status().json()
        if result.get('status')=='picker':
            target=next((p['url'] for p in result['picker'] if p['type']=='video'),'')
        elif result.get('status')=='tunnel':target=result['url']
        else:return False
        dst=urlsplit(target)
        if (dst.scheme,dst.netloc)!=(u.scheme,u.netloc) or dst.path.rstrip('/')!='/tunnel':return False
        job['state']='fetch'
        with tempfile.TemporaryDirectory(dir=job['dir']) as tmp:
            path=Path(tmp)/'video'
            async with client.stream('GET',target,timeout=60,follow_redirects=False) as stream:
                stream.raise_for_status()
                await bounded_write(stream,path)
            streams,dur=await probe(path)
            if 'video' not in streams:return False
            path.replace(job['dir']/'original')
        job.update(title=Path(str(result.get('filename') or 'Vídeo')).stem[:180],by='',image='',duration=dur,
                   provider='Cobalt',formats=['mp4','mp3'] if 'audio' in streams else ['mp4'])
        return True
    except (ValueError,KeyError,TimeoutError,httpx.HTTPError,Problem):return False

async def bounded_write(response,path):
    if int(response.headers.get('content-length',0))>LIMIT:raise Problem('O arquivo ultrapassa 250 MB.')
    with path.open('wb') as out:
        async for block in response.aiter_bytes(65536):
            if out.tell()+len(block)>LIMIT:raise Problem('O arquivo ultrapassa 250 MB.')
            out.write(block)

# yt-dl public demo for private testing. Configure your own HTTPS instance for deployment.
GIFT_API=os.environ.get('HPX_YTDL_URL','https://yt.gifted.co.ke').rstrip('/')

async def yt_links(job,client):
    if not GIFT_API or job['source']!='youtube':return False
    try:
        base=check(GIFT_API)
        if base.path or base.query or base.fragment:return False
        job['state']='checking'
        for attempt in range(2):
            try:
                r=await client.get(GIFT_API+'/api/dl',params={'url':job['url'],'quality':'720'},
                                   timeout=26,follow_redirects=False)
                if r.status_code not in (502,503,504):break
            except (httpx.TimeoutException,httpx.NetworkError):
                if attempt:raise
            if not attempt:await asyncio.sleep(1.5)
        if r.status_code==429:raise Problem('O YouTube está com muitas solicitações. Tente novamente em alguns minutos.')
        if not r.is_success:
            job['yt_failure']=f'O serviço de vídeo respondeu com erro {r.status_code}.'
            return False
        data=r.json()['results']
        seconds=data.get('durationSeconds') or data.get('duration')
        if isinstance(seconds,str) and re.fullmatch(r'(?:[0-9]+:){1,2}[0-5][0-9]',seconds):
            seconds=sum(int(v)*60**i for i,v in enumerate(reversed(seconds.split(':'))))
        duration=float(seconds)
        if not 0<duration<=SECONDS:return False
        choices={}
        for fmt,kind in [('mp4','video'),('mp3','audio')]:
            link=data['download'].get(kind+'Url')
            if not isinstance(link,str):continue
            target=check(link)
            if (target.netloc==base.netloc and not target.fragment
                    and re.fullmatch(r'/api/file/[A-Za-z0-9_.~-]+/'+kind,target.path)):
                choices[fmt]=link
        if not choices:return False
        video_id=parse_qs(urlsplit(job['url']).query)['v'][0]
        job.update(title=str(data.get('title') or 'Vídeo do YouTube')[:180],
                   by=str(data.get('author') or '')[:120],image='https://i.ytimg.com/vi/'+video_id+'/hqdefault.jpg',
                   provider='yt-dl',duration=duration,formats=list(choices),yt_files=choices)
        return True
    except (httpx.TimeoutException,TimeoutError):
        job['yt_failure']='A consulta ao serviço de vídeo demorou demais.'
        return False
    except (httpx.HTTPError,ValueError,TypeError,KeyError,AttributeError):
        job['yt_failure']='O serviço não retornou dados válidos para este vídeo.'
        return False

async def yt_file(job,fmt):
    with tempfile.TemporaryDirectory(dir=job['dir']) as folder:
        tmp=Path(folder)/'media'
        async with httpx.AsyncClient(verify=CA,timeout=75,follow_redirects=False) as client:
            job['state']='fetch'
            async with client.stream('GET',job['yt_files'][fmt]) as response:
                if not response.is_success:raise Problem('O link do arquivo expirou. Faça uma nova busca.')
                await bounded_write(response,tmp)
            streams,secs=await probe(tmp)
            if ('video' if fmt=='mp4' else 'audio') not in streams or abs(secs-job['duration'])>2.5:
                raise Problem('O YouTube devolveu uma mídia incompleta. Faça uma nova busca.')
            dest=job['dir']/('original' if fmt=='mp4' else 'audio-input')
            tmp.replace(dest)
            return dest

async def inspect_url(job):
    async with asyncio.timeout(320), httpx.AsyncClient(verify=CA,timeout=16,follow_redirects=False) as client:
        source=job['source']
        if source=='spotify':
            return await spotify_track(job,client)
        if source=='instagram' and '/share/' in job['url']:
            job['url']=await resolve_short(client,source,job['url'])
            if '/share/' in job['url']:raise Problem('Use o link direto do Reel em instagram.com/reel/.')
        if source=='youtube' and await yt_links(job,client):return
        try:
            await inspect_video(job,client)
        except (Problem,httpx.HTTPError,ValueError,TimeoutError) as failure:
            if await cobalt(job,client):return
            if source=='instagram':
                try:
                    return await ig_public(job,client)
                except (Problem,httpx.HTTPError,ValueError,TimeoutError):
                    try:
                        if await downloadgram(job,client):return
                    except (Problem,httpx.HTTPError,ValueError,TimeoutError):pass
                    if not snap_available(job):raise
                return await snap_video(job,client)
            if source=='youtube' and 'rede ou a plataforma' in str(failure):
                raise Problem(job.get('yt_failure','Não foi possível obter o vídeo do YouTube.')+' Tente mais tarde ou use Converter arquivo.')
            if source=='tiktok':
                await extract(job)
                streams,duration=await probe(await fetch_media(job,'mp4'))
                job.update(duration=duration,provider='TikTok',formats=['mp4','mp3'] if 'audio' in streams else ['mp4'])
                return
            raise

async def inspect_video(job,client):
    if job['source']=='tiktok':
        url=job['url']
        try:url=await resolve_short(client,'tiktok',url)
        except (httpx.HTTPError,Problem):pass
        res=await client.get('https://www.tikwm.com/api/',params={'url':url})
        info=res.raise_for_status().json().get('data') or {}
        if not info.get('play'):raise Problem('O TikTok não disponibilizou este vídeo.')
        job.update(title=(info.get('title') or 'Vídeo do TikTok')[:180],by=info.get('author',{}).get('unique_id',''),
              duration=info.get('duration') or 0,image=info.get('cover'),media=info['play'],formats=['mp4','mp3'])
        if job['duration']>SECONDS:raise Problem('O vídeo passa do limite de 60 minutos.')
    else:
        await extract(job)
    if job['source']!='youtube':
        path=await fetch_media(job,'mp4')
        streams,dur=await probe(path)
        if 'video' not in streams:raise Problem('A publicação não contém um vídeo.')
        job.update(duration=dur,formats=['mp4','mp3'] if 'audio' in streams else ['mp4'])

async def extract(job):
    data=await run(YTDLP+['--dump-single-json','--skip-download','-f','bv*+ba/b/bv','--',job['url']],60,job['dir'])
    meta=json.loads(data)
    if meta.get('entries') is not None:
        meta=next((e for e in meta['entries'] if e and e.get('formats')),None)
    if not meta or not meta.get('formats'):raise Problem('Nenhum vídeo público encontrado.')
    if meta.get('is_live'):raise Problem('Aguarde a transmissão terminar para fazer o download.')
    dur=meta.get('duration') or 0
    if dur>SECONDS:raise Problem('O vídeo passa do limite de 60 minutos.')
    job.update(title=(meta.get('title') or 'Vídeo')[:180],duration=dur,by=meta.get('uploader') or meta.get('channel') or '',
          image=meta.get('thumbnail'),formats=['mp4','mp3'],use_ytdlp=True)
    (job['dir']/'video.json').write_text(json.dumps(meta))

async def external(url,path,source):
    allowed={'spowload':('rapid.dlapi.app',),
             'downloadgram':('cdn.downloadgram.org','cdninstagram.com','fbcdn.net'),
             'tiktok':('tiktokcdn.com','tiktokcdn-us.com','tiktokcdn-eu.com','tikwm.com','tiktokv.com','tiktok.com'),
             'instagram':('cdninstagram.com','fbcdn.net')}[source]
    async with httpx.AsyncClient(verify=CA,timeout=30) as client:
        for i in range(5):
            h=check(url).hostname
            if not any(h==a or h.endswith('.'+a) for a in allowed):break
            async with client.stream('GET',url) as r:
                if r.is_redirect:
                    url=urljoin(url,r.headers['location']);continue
                r.raise_for_status()
                await bounded_write(r,path)
                return
    raise Problem('A plataforma mudou o endereço do arquivo. Faça uma nova busca.')

SAFE=['-v','error','-protocol_whitelist','file','-format_whitelist','mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,mp3,aac,ogg,wav,flac,avi']
async def probe(path):
    if not path.exists() or path.stat().st_size>LIMIT:raise Problem('Arquivo ausente ou maior que 250 MB.')
    info=json.loads(await run(['ffprobe',*SAFE,'-show_entries','stream=codec_name,codec_type,width,height:format=duration','-of','json',str(path)],22,path.parent))
    duration=float(info['format'].get('duration',0))
    if not 0<duration<=SECONDS:raise Problem('Use uma mídia válida com até 60 minutos.')
    streams={s['codec_type']:s for s in info['streams']}
    v=streams.get('video',{})
    if v.get('width',0)*v.get('height',0)>9000000:raise Problem('A resolução máxima de entrada é 4K.')
    return streams,duration

async def fetch_media(job,fmt):
    d,src=job['dir'],job['source']
    path=d/'original'
    if src=='youtube' and fmt=='mp3' and (d/'audio-input').exists():return d/'audio-input'
    if src=='youtube' and job.get('yt_files') and not path.exists():
        return await yt_file(job,fmt)
    if job.get('use_ytdlp') and not path.exists():
        job['state']='fetch'
        choose='bv*[height<=1080][ext=mp4][vcodec^=avc1]+ba[ext=m4a]/b[ext=mp4]/bv*[height<=1080]+ba/b/bv'
        if fmt=='mp3':choose='ba/b/bv'
        if src=='instagram': choose='b[ext=mp4]/bv+ba/0/1/2/bv'
        await run(YTDLP+['--load-info-json','video.json','--abort-on-unavailable-fragments','-f',choose,'--merge-output-format','mp4','-o','in.%(ext)s'],220,d)
        files=[p for p in d.glob('in.*') if p.suffix in ('.mp4','.webm','.m4a','.mkv','.opus','.mp3')]
        if not files:raise Problem('A plataforma não entregou um arquivo de até 250 MB.')
        path=d/('audio-input' if fmt=='mp3' and src=='youtube' else 'original')
        files[0].replace(path)
    elif not path.exists():
        job['state']='fetch'
        tmp=d/'receiving'
        await external(job['media'],tmp,src)
        tmp.replace(path)
    return path

async def produce(job,fmt):
    d=job['dir']
    try:
        path=await fetch_media(job,fmt)
    except (Problem,TimeoutError,httpx.HTTPError):
        if job['source']!='youtube':raise
        async with httpx.AsyncClient(verify=CA,timeout=16) as client:
            if await cobalt(job,client):
                path=d/'original'
            elif not job.get('yt_files') and await yt_links(job,client) and fmt in job['yt_files']:
                path=await yt_file(job,fmt)
            else:raise
    job['state']='convert'
    streams,duration=await probe(path)
    if job['source']=='youtube' and job.get('duration') and duration < job['duration']-2:
        raise Problem('O arquivo recebido do YouTube ficou incompleto. Faça uma nova busca.')
    args=['ffmpeg','-nostdin','-y',*SAFE,'-i',str(path),'-map_metadata','-1','-sn','-dn']
    if fmt=='mp3':
        if 'audio' not in streams:raise Problem('O vídeo não tem uma faixa de áudio disponível.')
        args+=['-map','0:a:0','-vn','-c:a','libmp3lame','-b:a','192k','-ar','44100','-ac','2']
    else:
        if 'video' not in streams:raise Problem('Arquivo sem vídeo. Escolha MP3.')
        args+=['-map','0:v:0','-map','0:a:0?']
        if streams['video']['codec_name']=='h264':args+=['-c:v','copy']
        else:args+=['-vf','scale=min(1920\\,iw):-2','-c:v','libx264','-pix_fmt','yuv420p','-preset','veryfast','-threads','2','-crf','21']
        args+=['-c:a','aac','-b:a','160k','-movflags','+faststart']
    if job['source']=='spotify':
        args+=['-metadata','title='+job['title'],'-metadata','artist='+job['by']]
    dest=d/('HPX.'+fmt)
    tmp=d/('writing.'+fmt)
    await run(args+[str(tmp)],420,d)
    _,actual=await probe(tmp)
    if actual<duration-.7:raise Problem('A conversão ficou incompleta. Tente outro formato.')
    tmp.replace(dest)
    job['size']=dest.stat().st_size

def error_message(e):
    if isinstance(e,Problem):return str(e)
    if isinstance(e,(TimeoutError,httpx.TimeoutException)):return 'Tempo de espera esgotado. Tente novamente.'
    if isinstance(e,httpx.HTTPError):return 'Não foi possível acessar a plataforma. Tente novamente mais tarde.'
    return 'Não foi possível processar esta mídia. Confira o link e tente novamente.'

def prune():
    for key,job in list(JOBS.items()):
        if job['state'] in ('ready','done','error') and time.monotonic()-job['last']>900:
            shutil.rmtree(job['dir'],ignore_errors=True);JOBS.pop(key,None)

async def cleanup():
    while True:
        await asyncio.sleep(60);prune()

@asynccontextmanager
async def lifespan(app):
    task=asyncio.create_task(cleanup())
    yield
    task.cancel()
    for t in ACTIVE:t.cancel()

app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
@app.middleware('http')
async def protect(req,call):
    if req.method=='POST' and req.headers.get('X-HPX')!='1':return JSONResponse({'detail':'Requisição inválida.'},403)
    res=await call(req)
    res.headers['Content-Security-Policy']="default-src 'self'; img-src 'self' https: data:; style-src 'self'; object-src 'none'; frame-ancestors 'self'; base-uri 'none'"
    res.headers['X-Content-Type-Options']='nosniff'
    res.headers['Referrer-Policy']='no-referrer'
    if req.url.path.startswith('/api/'):res.headers['Cache-Control']='no-store'
    elif req.url.path in ('/','/index.html','/client.js','/style.css'):res.headers['Cache-Control']='no-cache'
    return res

def new(source,url=''):
    prune()
    if len(JOBS)>=36 or shutil.disk_usage(ROOT).free<950*1024**2:raise Problem('Servidor ocupado. Tente novamente mais tarde.')
    token=secrets.token_urlsafe(20)
    d=ROOT/token;d.mkdir()
    job=dict(id=token,source=source,url=url,dir=d,state='loading',last=time.monotonic(),error='')
    JOBS[token]=job
    return job

def get(key):
    if key not in JOBS:raise HTTPException(404,'Sessão expirada. Faça uma nova busca.')
    return JOBS[key]

def public(job):
    result={k:job[k] for k in ('id','state','source','title','by','duration','image','formats','size','format','error','provider','origin') if k in job}
    return result

async def task(job,fmt=None):
    try:
        async with SLOTS:
            if fmt:await produce(job,fmt)
            else:await inspect_url(job)
        job['state']='done' if fmt else 'ready'
    except Exception as e:
        if not fmt:job.pop('formats',None)
        job.update(state='error',error=error_message(e))
    finally:job['last']=time.monotonic()

def launch(job,fmt=None):
    job.update(state='queue',error='')
    t=asyncio.create_task(task(job,fmt));ACTIVE.add(t);t.add_done_callback(ACTIVE.discard)
    return public(job)

@app.exception_handler(Problem)
async def fail(req,e):return JSONResponse({'detail':str(e)},422)

@app.post('/api/search')
async def search(req:Request):
    if int(req.headers.get('content-length','0'))>6000:raise Problem('Link muito longo.')
    try:url=(await req.json())['url']
    except Exception:raise Problem('Link inválido.')
    if not isinstance(url,str) or len(url)>4096:raise Problem('Link inválido.')
    source,address=parse(url)
    # Reuse only finished, already validated files. Never share uploads or job IDs.
    job=new(source,address)
    for prior in list(JOBS.values()):
        if (prior is job or prior.get('source')!=source or prior.get('url')!=address
            or prior['state'] not in ('ready','done') or not prior.get('formats')
            or time.monotonic()-prior['last']>900 or not (prior['dir']/'original').is_file()):continue
        try:os.link(prior['dir']/'original',job['dir']/'original')
        except OSError:continue
        for k in ('title','by','duration','image','formats','provider','origin'):
            if k in prior:job[k]=prior[k]
        job['state']='ready'
        return public(job)
    return launch(job)

@app.post('/api/file')
async def upload(req:Request):
    if int(req.headers.get('content-length','0'))>LIMIT:raise Problem('Limite de 250 MB por arquivo.')
    job=new('local');path=job['dir']/'original'
    try:
        async with asyncio.timeout(240):
            with path.open('wb') as out:
                async for part in req.stream():
                    if out.tell()+len(part)>LIMIT:raise Problem('Limite de 250 MB por arquivo.')
                    out.write(part)
            streams,dur=await probe(path)
        formats=(['mp4'] if 'video' in streams else [])+(['mp3'] if 'audio' in streams else [])
        if not formats:raise Problem('Arquivo incompatível.')
        job.update(duration=dur,title='Arquivo do aparelho',by='',image='',formats=formats,state='ready')
        return public(job)
    except BaseException as e:
        shutil.rmtree(job['dir'],ignore_errors=True);JOBS.pop(job['id'],None)
        if not isinstance(e,Exception):raise
        raise Problem(error_message(e))

@app.get('/api/status/{key}')
async def status(key:str):return public(get(key))
@app.post('/api/convert/{key}/{fmt}')
async def convert(key:str,fmt:str):
    job=get(key)
    if job['state'] not in ('ready','error','done') or fmt not in job.get('formats',[]):raise Problem('Formato indisponível.')
    job.update(format=fmt,error='')
    file=job['dir']/('HPX.'+fmt)
    if file.exists():
        job.update(state='done',size=file.stat().st_size);return public(job)
    return launch(job,fmt)
@app.get('/api/download/{key}/{fmt}')
async def download(key:str,fmt:str):
    job=get(key)
    if fmt not in ('mp3','mp4'):raise HTTPException(404)
    f=job['dir']/('HPX.'+fmt)
    if not f.exists():raise HTTPException(404,'Arquivo indisponível.')
    title=re.sub(r'[^\w .-]+','',job['title']).strip(' .')[:65] or 'HPX'
    if job['source']=='spotify':title=re.sub(r'[^\w .-]+','',job['by'])[:60]+' - '+title
    return FileResponse(f,filename=title+'.'+fmt,media_type='audio/mpeg' if fmt=='mp3' else 'video/mp4')
@app.get('/')
@app.get('/index.html')
async def homepage(req:Request):
    base=os.environ.get('HPX_PUBLIC_URL') or os.environ.get('RENDER_EXTERNAL_URL') or str(req.base_url)
    url=html.escape(base.rstrip('/')+'/capa.jpg',quote=True)
    content=(STATIC/'index.html').read_text().replace('content="/capa.jpg"',f'content="{url}"')
    return HTMLResponse(content)

app.mount('/',StaticFiles(directory=STATIC,html=True))
