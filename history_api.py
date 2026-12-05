"""Local HTTP interface shared by the application and integration tests."""
import json
import re
import sqlite3
import traceback
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from scene_store import Drafts,SceneStore,Expired,NotFound,encode

ROOT=Path(__file__).resolve().parent
DEFAULT_DB=ROOT/'local_data/scenes.sqlite3'
MAX_BYTES=16*1024*1024
SAMPLES={'pears':'scene_01.jpg','oranges':'scene_08.jpg','lemons':'scene_12.jpg'}

class Handler(BaseHTTPRequestHandler):
    def send(self,mime,data,status=200,download=None):
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('X-Frame-Options','DENY')
        if download:self.send_header('Content-Disposition',f'attachment; filename="{download}"')
        self.end_headers()
        self.wfile.write(data)

    def json(self,data,status=200):
        self.send('application/json; charset=utf-8',encode(data).encode(),status)

    def dispatch(self):
        port=self.server.server_port
        hosts={f'127.0.0.1:{port}',f'localhost:{port}'}
        if port==80:hosts.update(['127.0.0.1','localhost'])
        host=self.headers.get('Host','').lower()
        if host not in hosts or self.headers.get('Origin','http://'+host)!='http://'+host or self.headers.get('Sec-Fetch-Site')=='cross-site' and self.path!='/':
            return self.json({'error':'Открой приложение по локальному адресу.'},403)
        try:
            if self.command=='GET':self.get()
            else:self.post()
        except (BrokenPipeError,ConnectionResetError):pass
        except (NotFound,Expired,ValueError) as exc:
            status=404 if isinstance(exc,NotFound) else 410 if isinstance(exc,Expired) else 400
            self.json({'error':str(exc)},status)
        except sqlite3.Error:
            traceback.print_exc()
            self.json({'error':'Не удалось обратиться к базе истории. Проверь доступ к файлу и место на диске.'},503)
        except Exception:
            traceback.print_exc()
            self.json({'error':'Ошибка обработки. Подробности в консоли приложения.'},500)
    do_GET=do_POST=dispatch

    def get(self):
        path=self.path
        assets={'/':('detector.html','text/html'),'/history.js':('history.js','text/javascript'),'/history.css':('history.css','text/css')}
        if path in assets:
            name,mime=assets[path]
            return self.send(mime+'; charset=utf-8',(ROOT/name).read_bytes())
        if path=='/favicon.ico':return self.send('image/x-icon',b'',204)
        if path.startswith('/sample/') and path[8:] in SAMPLES:
            return self.send('image/jpeg',(ROOT/'pilot'/SAMPLES[path[8:]]).read_bytes())
        if path=='/scenes':return self.json(self.server.store.page(1))
        if path.startswith('/scenes?'):
            match=re.fullmatch(r'/scenes\?page=([1-9][0-9]{0,8})',path)
            if not match:raise ValueError('Проверь номер страницы.')
            return self.json(self.server.store.page(int(match[1])))
        match=re.fullmatch(r'/scenes/([1-9][0-9]{0,17})(?:/(image|thumbnail))?',path)
        if match:
            sid=int(match[1])
            if match[2]:return self.send('image/jpeg',self.server.store.image(sid,match[2]=='thumbnail'))
            return self.json(self.server.store.records([sid])[0])
        raise NotFound('Страница отсутствует.')

    def post(self):
        size=int(self.headers.get('Content-Length','0'))
        if not 0<size<=MAX_BYTES:raise ValueError('Выбери файл размером до 16 МБ.')
        if self.path=='/detect':
            result=self.server.detector.detect(self.rfile.read(size))
            return self.json(dict(result,draft_id=self.server.drafts.put(result)))
        if self.path not in ('/scenes','/export'):raise NotFound('Страница отсутствует.')
        if self.headers.get_content_type()!='application/json' or size>1024*1024:
            raise ValueError('Ожидается JSON до 1 МБ.')
        try:payload=json.loads(self.rfile.read(size))
        except (ValueError,RecursionError):raise ValueError('Не удалось прочитать JSON.')
        if not isinstance(payload,dict):raise ValueError('Нужен объект JSON.')
        if self.path=='/scenes':
            sid=self.server.store.save(self.server.drafts,payload)
            return self.json(self.server.store.records([sid])[0])
        ids=payload.get('ids')
        if (ids is None and payload.get('all') is not True) or (ids is not None and payload.get('all')):
            raise ValueError('Укажи выбранные записи или всю историю.')
        fmt=payload.get('format')
        data=self.server.store.export(fmt,ids)
        mime='application/json' if fmt=='json' else 'text/csv'
        return self.send(mime+'; charset=utf-8',data,download=f'fruit-scenes.{fmt}')

def server_for(detector,port,db):
    store=SceneStore(db)
    server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    server.store,server.drafts,server.detector=store,Drafts(),detector
    return server

