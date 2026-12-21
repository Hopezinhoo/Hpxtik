import time, subprocess, unittest
from fastapi.testclient import TestClient
import app

class Tests(unittest.TestCase):
    def test_links(self):
        for link,expected in [
            ('youtu.be/jNQXAC9IVRw?t=10','youtube'),
            ('www.youtube.com/shorts/jNQXAC9IVRw?feature=shared','youtube'),
            ('https://www.youtube.com/watch?v=jNQXAC9IVRw&list=123','youtube'),
            ('open.spotify.com/intl-pt/track/4cOdK2wGLETKBW3PvgPWqT?abc','spotify'),
            ('www.instagram.com/reels/ZXYtest1234/?igsh=abc','instagram'),
            ('vt.tiktok.com/TEST12345/','tiktok')]:
            self.assertEqual(app.parse(link)[0],expected)
            self.assertNotIn('list=',app.parse(link)[1])

    def test_reject(self):
        for link in ['https://localhost','http://www.tiktok.com/', 'https://youtube.com.example.org/watch?v=jNQXAC9IVRw',
          'https://www.youtube.com@127.0.0.1/', 'https://open.spotify.com/album/1','https://www.youtube.com:123/watch?v=jNQXAC9IVRw']:
            with self.assertRaises(app.Problem):app.parse(link)

    def test_local_conversion(self):
        with TestClient(app.app) as c:
            header={'X-HPX':'1'}
            self.assertEqual(c.post('/api/search',json={'url':'no'}).status_code,403)
            self.assertEqual(c.post('/api/file',content=b'bad data',headers=header).status_code,422)
            payload=subprocess.check_output(['ffmpeg','-v','error','-f','lavfi','-i','sine=frequency=410:duration=0.8','-f','wav','-'])
            r=c.post('/api/file',content=payload,headers=header).json()
            self.assertEqual(r['formats'],['mp3'])
            j=app.JOBS[r['id']]
            c.post('/api/convert/'+r['id']+'/mp3',headers=header).raise_for_status()
            for _ in range(100):
                if c.get('/api/status/'+r['id']).json()['state']=='done':break
                time.sleep(.05)
            self.assertEqual(j['state'],'done')
            f=c.get('/api/download/'+r['id']+'/mp3')
            self.assertEqual(f.status_code,200)
            self.assertTrue(f.content.startswith(b'ID3'))
            self.assertEqual(c.post('/api/convert/'+r['id']+'/mp4',headers=header).status_code,422)
            j['last']-=9999;app.prune()
            self.assertFalse(j['dir'].exists())

class ProviderTests(unittest.IsolatedAsyncioTestCase):
    def test_matching_requires_full_track(self):
        song=dict(title="Song . . . (prod. artist & team)",uploader='artist',duration=166.448)
        def matches(**extra):
            return app.matches({**song,**extra},'artist','song.',166.401)
        self.assertTrue(matches())
        for bad in [dict(duration=16),dict(duration=None),dict(title='Song (slowed)'),
                    dict(uploader='cover'),dict(title='SONG remix')]:
            self.assertFalse(matches(**bad))

    def test_embed(self):
        import json
        url='https://scontent.cdninstagram.com/reel.mp4?foo=1&bar=2'
        data=json.dumps({'video_url':url})
        self.assertEqual(list(app.ig_candidates(json.dumps(data))),[url])
        escaped=json.dumps(data).replace('/',r'\\\/').replace('&',r'\\u0026')
        self.assertEqual(list(app.ig_candidates(escaped)),[url])
        self.assertEqual(list(app.ig_candidates(data.replace('cdninstagram.com','cdninstagram.com.test'))),[])

    async def test_cobalt(self):
        import os,httpx,tempfile
        from unittest.mock import patch
        payload=subprocess.check_output(['ffmpeg','-v','error','-f','lavfi','-i','color=size=96x64:duration=0.8',
          '-f','lavfi','-i','sine=duration=0.8','-f','mp4','-movflags','frag_keyframe+empty_moov','-'])
        origin='https://service.example'
        target=origin+'/tunnel?id=1'
        def mock(request):
            if request.method=='POST':
                self.assertEqual(request.headers.get('Authorization'),'Api-Key testing')
                return httpx.Response(200,json=dict(url=target,status='tunnel',filename='Exemplo.mp4'))
            self.assertNotIn('Authorization',request.headers)
            self.assertEqual(str(request.url),origin+'/tunnel?id=1')
            return httpx.Response(200,content=payload)
        with patch.dict(os.environ,COBALT_API_URL=origin,COBALT_API_KEY='testing'),tempfile.TemporaryDirectory() as tmp:
            job=dict(url='https://www.youtube.com/watch?v=jNQXAC9IVRw',source='youtube',dir=app.Path(tmp))
            async with httpx.AsyncClient(transport=httpx.MockTransport(mock)) as client:
                self.assertTrue(await app.cobalt(job,client))
                self.assertEqual(job['formats'],['mp4','mp3'])
                for fmt in job['formats']:
                    await app.produce(job,fmt)
                    self.assertGreater(job['size'],1000)
                for target in ['https://other.example/tunnel','https://service.example/arbitrary']:
                    self.assertFalse(await app.cobalt(job,client))

class SnapTests(unittest.IsolatedAsyncioTestCase):
    async def test_automatic_instagram(self):
        from unittest.mock import patch
        job=dict(source='instagram',url=app.parse('https://www.instagram.com/reel/AbCdEf123/?igsh=private')[1])
        with patch.object(app,'SNAP_ENABLED',True),patch.object(app,'inspect_video') as direct, \
             patch.object(app,'cobalt',return_value=False),patch.object(app,'ig_public') as embed, \
             patch.object(app,'downloadgram',return_value=False) as gram, patch.object(app,'snap_video') as snap:
            await app.inspect_url(job)
            snap.assert_not_awaited()
            direct.side_effect=app.Problem('unavailable')
            await app.inspect_url(job)
            embed.assert_awaited_once()
            snap.assert_not_awaited()
            embed.side_effect=app.Problem('unavailable')
            await app.inspect_url(job)
            gram.assert_awaited_once()
            snap.assert_awaited_once()
            gram.return_value=True
            await app.inspect_url(job)
            snap.assert_awaited_once()
            gram.return_value=False
            self.assertIs(snap.await_args.args[0],job)
            self.assertEqual(job['url'],'https://www.instagram.com/reel/AbCdEf123/')
            with patch.object(app,'SNAP_ENABLED',False):
                with self.assertRaises(app.Problem):await app.inspect_url(job)
            snap.assert_awaited_once()
            for extra in [dict(source='youtube'),dict(url='https://www.instagram.com/share/reel/dgahkxz/'),
                         dict(url='https://www.instagram.com/reel/AbCdEf12345/?token=private')]:
                self.assertFalse(app.snap_available({**job,**extra}))

    async def test_snap_quota_and_domains(self):
        import httpx, json, tempfile
        from unittest.mock import patch
        calls=[]
        address=app.parse('https://www.instagram.com/reel/AbCdEf12345/?igsh=private')[1]
        def mock(req):
            self.assertEqual(str(req.url),'https://snapinsta.com.br/api/download.php')
            self.assertEqual(json.loads(req.content),dict(url='https://www.instagram.com/reel/AbCdEf12345/'))
            calls.append(1)
            if len(calls)==1:return httpx.Response(429)
            if len(calls)==2:return httpx.Response(200,json={'status':False})
            return httpx.Response(200,json={'status':True,'media':[dict(fileType='video/mp4',url='https://example.org/not-cdn.mp4')]})
        with tempfile.TemporaryDirectory() as tmp,patch.object(app,'SNAP_COUNTER',app.Path(tmp)/'count.json'):
            async with httpx.AsyncClient(transport=httpx.MockTransport(mock)) as client:
                for message in ['limite','mídia','endereço','limite diário']:
                    with self.assertRaisesRegex(app.Problem,message):
                        await app.snap_video(dict(dir=app.Path(tmp),url=address),client)
                self.assertEqual(len(calls),3)

class OnlineTests(unittest.IsolatedAsyncioTestCase):
    async def test_yt_links(self):
        import httpx
        from unittest.mock import patch
        data={'duration':'2:58','durationSeconds':178,
              'download':{'videoUrl':'https://example.org/api/file/opaque-key/video?download=true',
                          'audioUrl':'https://example.org/api/file/opaque-key/audio?download=true'}}
        def reply(req):
            return httpx.Response(200,json={'results':data})
        with patch.object(app,'GIFT_API','https://example.org'):
            async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
                for value in [178,'2:58','0:02:58']:
                    data['duration']=value
                    job={'source':'youtube','url':'https://www.youtube.com/watch?v=abc123DEfG1'}
                    self.assertTrue(await app.yt_links(job,client))
                    self.assertEqual(job['duration'],178)
                    self.assertEqual(job['formats'],['mp4','mp3'])
                    data.pop('durationSeconds',None)
                data['download']={'videoUrl':'https://example.org.invalid/api/file/abc/video'}
                self.assertFalse(await app.yt_links(job,client))

    def test_gram(self):
        content=r'''<a href="https://random.invalid/">link</a><a\x20href=\x22https://cdn.downloadgram.org/?token=abc.def\x22>download</a>'''
        self.assertEqual(list(app.gram_links(content)),['https://cdn.downloadgram.org/?token=abc.def'])

    async def test_spotify_metadata_mismatch(self):
        import json, httpx
        key='1'*22
        job={'source':'spotify','url':'https://open.spotify.com/track/'+key}
        def reply(req):
            self.assertEqual(req.method,'GET')
            record={'id':key,'type':'track','artists':[{'name':'Artist'}],'name':'Song','duration_ms':16000}
            payload=json.dumps(json.dumps(record))
            return httpx.Response(200,text='<meta name="csrf-token" content="form"><script>let urldata = '+payload+';</script>')
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            self.assertFalse(await app.spowload(job,client,{'duration':166000}))
            self.assertNotIn('formats',job)

    def test_site_cover(self):
        with TestClient(app.app) as client:
            html=client.get('/').text
            self.assertIn('property="og:image"',html)
            self.assertNotIn('Tentar via SnapInsta',html)
            self.assertEqual(client.get('/capa.jpg').headers.get('content-type'),'image/jpeg')
            self.assertEqual(client.get('/icon.png').headers.get('content-type'),'image/png')
