"""Acceptance check with real weights, HTTP and a full Python process restart."""
import base64,csv,io,json,os,re,subprocess,sys,tempfile,time
from contextlib import contextmanager
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from PIL import Image
ROOT=Path(__file__).resolve().parent

@contextmanager
def app(directory):
    log=directory/'server.log'
    with log.open('wb') as f:
        env=os.environ.copy(); exe=sys.executable
        if os.name=='nt' and sys.prefix!=sys.base_prefix:
            env['__PYVENV_LAUNCHER__']=sys.executable;exe=sys._base_executable
        proc=subprocess.Popen([exe,'-u',str(ROOT/'app.py'),'--port','0','--db',str(directory/'history.sqlite3')],
                env=env,cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:
            for _ in range(900):
                report=log.read_text('utf-8',errors='replace')
                match=re.search(r'^http://127\.0\.0\.1:\d+',report,re.M)
                if proc.poll() is not None:raise RuntimeError(report)
                if match:break
                time.sleep(.1)
            else:raise TimeoutError(report)
            def call(path,body=None,code=200):
                headers={}
                if isinstance(body,dict):
                    headers['Content-Type']='application/json';body=json.dumps(body).encode()
                try:res=urlopen(Request(match[0]+path,data=body,headers=headers),timeout=60)
                except HTTPError as e:res=e
                with res:
                    data=res.read()
                    assert res.code==code,(path,res.code,data[:150])
                    return json.loads(data) if res.headers.get_content_type()=='application/json' else data
            yield call
        finally:
            if proc.poll() is None:proc.terminate()
            proc.wait(timeout=30)

def main():
    with tempfile.TemporaryDirectory() as folder:
        saved=[];images=[]
        with app(Path(folder)) as call:
            call('/detect',b'bad',400)
            raw=call('/sample/pears')
            png=io.BytesIO();Image.new('RGB',(128,128),'white').save(png,'PNG')
            for i,content in enumerate((raw,png.getvalue())):
                scene=call('/detect',content)
                assert call('/scenes')['total']==i
                if not i:assert scene['boxes']
                else:assert not scene['boxes']
                payload=dict(draft_id=scene['draft_id'],name=['Груши.jpg','Пусто.png'][i],include_pieces=True,portion_g={'pear':150})
                r=call('/scenes',payload)
                assert r==call('/scenes',payload)
                assert r['boxes']==scene['boxes'] and r['portion_g']==payload['portion_g']
                saved.append(r);images.append(base64.b64decode(scene['preview'].split(',')[1]))
            draft=call('/detect',png.getvalue())
        with app(Path(folder)) as call:
            assert call('/scenes')['total']==2
            call('/scenes',dict(name='expired',draft_id=draft['draft_id']),410)
            for r,img in zip(saved,images):
                assert call('/scenes/'+str(r['id']))==r
                assert call(r['image_url'])==img
            for fmt in ('csv','json'):
                for subset in (saved,saved[:1],saved[1:]):
                    selection={'all':True} if len(subset)==2 else {'ids':[r['id'] for r in subset]}
                    result=call('/export',dict(format=fmt,**selection))
                    if fmt=='json':assert result['scenes']==subset[::-1]
                    else:
                        rows=list(csv.DictReader(io.StringIO(result.decode('utf-8-sig'))))
                        assert len(rows)==sum(max(1,len(r['boxes'])) for r in subset)
                        assert {r['name'] for r in rows}=={r['name'] for r in subset}
            call('/export',dict(ids=[],format='json'),400)
            call('/scenes/123456',code=404)
    print('PASS · JPEG / PNG, explicit save, empty scene, restart, exact records and image bytes, JSON / CSV selection and all')
if __name__=='__main__':main()


