"""SQLite snapshots of local inference. Drafts never touch disk before Save."""
import base64
from collections import OrderedDict
from contextlib import closing, contextmanager
import csv
from datetime import datetime, timezone
import io
import json
import math
from pathlib import Path
import secrets
import sqlite3
import threading
import time
from PIL import Image

KINDS = ('apple', 'banana', 'pear', 'orange')
LABELS = KINDS + tuple(k+'_piece' for k in KINDS)
PREFIX = 'data:image/jpeg;base64,'
PAGE_SIZE = 8

def encode(obj):
    return json.dumps(obj,ensure_ascii=False,allow_nan=False)

class NotFound(Exception): pass
class Expired(Exception): pass

class Drafts:
    def __init__(self, limit=16, ttl=3600):
        self.items=OrderedDict()
        self.lock=threading.Lock()
        self.limit,self.ttl=limit,ttl

    def _expire(self):
        while self.items and time.monotonic()-next(iter(self.items.values()))[0]>=self.ttl:
            self.items.popitem(last=False)

    def put(self, result):
        token=secrets.token_hex(16)
        with self.lock:
            self._expire()
            self.items[token]=(time.monotonic(),result)
            while len(self.items)>self.limit:self.items.popitem(last=False)
        return token

    def get(self, token):
        with self.lock:
            self._expire()
            return self.items.get(token,(0,None))[1]

def metadata(payload):
    token=payload.get('draft_id')
    title=payload.get('name')
    pieces=payload.get('include_pieces',False)
    portions=payload.get('portion_g',{})
    if not isinstance(token,str) or len(token)!=32 or not token.isascii():
        raise ValueError('Не указан результат анализа.')
    if not isinstance(title,str) or not title.strip() or len(title)>255 or not title.isprintable():
        raise ValueError('Нужно название без управляющих символов, до 255 знаков.')
    if type(pieces)!=bool or not isinstance(portions,dict) or portions.keys()-set(KINDS):
        raise ValueError('Проверь настройки сцены.')
    for v in portions.values():
        if type(v) not in (int,float) or not 0<=v<=1e12 or not math.isfinite(v):
            raise ValueError('Проверь массу порции.')
    return token,title.strip(),pieces,portions

class SceneStore:
    def __init__(self,path):
        self.path=Path(path).resolve()
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS scenes(
                id INTEGER PRIMARY KEY, token TEXT NOT NULL UNIQUE,
                saved_at TEXT NOT NULL, name TEXT NOT NULL, image BLOB NOT NULL,
                thumbnail BLOB NOT NULL, info TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS detections(
                scene_id INTEGER NOT NULL REFERENCES scenes(id), ordinal INTEGER NOT NULL,
                label TEXT NOT NULL, confidence REAL NOT NULL CHECK(confidence BETWEEN 0 AND 1),
                x1 REAL NOT NULL, y1 REAL NOT NULL, x2 REAL NOT NULL, y2 REAL NOT NULL,
                PRIMARY KEY(scene_id,ordinal));
            """)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path,timeout=10)) as db:
            db.execute('PRAGMA foreign_keys=ON')
            with db:yield db

    def save(self,drafts,payload):
        token,name,pieces,portions=metadata(payload)
        result=drafts.get(token)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT id FROM scenes WHERE token=?',(token,)).fetchone()
            if old:return old[0]
            if result is None:raise Expired('Срок хранения черновика истёк. Загрузи фото снова.')
            image=base64.b64decode(result['preview'].removeprefix(PREFIX),validate=True)
            thumb=io.BytesIO()
            with Image.open(io.BytesIO(image)) as im:
                im.thumbnail((112,96));im.save(thumb,'JPEG',quality=78)
            info={k:result[k] for k in ('model','config_sha256','threshold','piece_threshold','size','source_size')}
            info.update(include_pieces=pieces,portion_g=portions)
            stamp=datetime.now(timezone.utc).isoformat(timespec='milliseconds')
            sid=db.execute('INSERT INTO scenes(token,saved_at,name,image,thumbnail,info) VALUES(?,?,?,?,?,?)',
                           (token,stamp,name,image,thumb.getvalue(),encode(info))).lastrowid
            db.executemany('INSERT INTO detections VALUES(?,?,?,?,?,?,?,?)',
                [(sid,i,b['label'],b['confidence'],*b['xyxy']) for i,b in enumerate(result['boxes'])])
            return sid

    @staticmethod
    def record(db,row,summary=False):
        sid,stamp,name,info=row
        values=json.loads(info)
        counts=dict.fromkeys(LABELS,0)
        boxes=[]
        for label,conf,*xy in db.execute('SELECT label,confidence,x1,y1,x2,y2 FROM detections WHERE scene_id=? ORDER BY ordinal',(sid,)):
            counts[label]+=1
            if not summary:boxes.append(dict(label=label,confidence=conf,xyxy=xy))
        values.update(id=sid,name=name,saved_at=stamp,image_url=f'/scenes/{sid}/image',counts=counts)
        if not summary:values['boxes']=boxes
        return values

    def page(self,page):
        with self.db() as db:
            db.execute('BEGIN')
            total=db.execute('SELECT COUNT(*) FROM scenes').fetchone()[0]
            rows=db.execute('SELECT id,saved_at,name,info FROM scenes ORDER BY id DESC LIMIT ? OFFSET ?',
                            (PAGE_SIZE,(page-1)*PAGE_SIZE))
            return dict(total=total,page=page,page_size=PAGE_SIZE,records=[self.record(db,r,True) for r in rows])

    def image(self,sid,small=False):
        with self.db() as db:
            row=db.execute('SELECT thumbnail FROM scenes WHERE id=?' if small else 'SELECT image FROM scenes WHERE id=?',(sid,)).fetchone()
            if not row:raise NotFound('Сцена отсутствует.')
            return row[0]

    def records(self,ids=None):
        with self.db() as db:
            db.execute('BEGIN')
            query='SELECT id,saved_at,name,info FROM scenes'
            if ids is None:rows=db.execute(query+' ORDER BY id DESC')
            else:
                rows=[db.execute(query+' WHERE id=?',(sid,)).fetchone() for sid in sorted(set(ids),reverse=True)]
                if None in rows:raise NotFound('Одна из выбранных сцен отсутствует.')
            return [self.record(db,row) for row in rows]

    def export(self,fmt,ids):
        if fmt not in ('csv','json'):raise ValueError('Выбери CSV или JSON.')
        if ids is not None and (not isinstance(ids,list) or not ids or any(type(i)!=int or not 1<=i<2**63 for i in ids)):
            raise ValueError('Выбери записи для экспорта.')
        rows=self.records(ids)
        if fmt=='json':
            return encode(dict(schema_version=1,coordinates='normalized_xyxy',scenes=rows)).encode('utf-8')
        out=io.StringIO(newline='')
        writer=csv.writer(out)
        keys=['id','saved_at','name','image_url','model','config_sha256','threshold','piece_threshold','include_pieces']
        writer.writerow(keys+['width','height','source_width','source_height']+list(LABELS)+[k+'_g' for k in KINDS]+['label','confidence','x1_norm','y1_norm','x2_norm','y2_norm'])
        for r in rows:
            if r['name'].lstrip().startswith(('=','+','-','@')):r['name']="'"+r['name']
            header=[r[k] for k in keys]+r['size']+r['source_size']+[r['counts'][k] for k in LABELS]+[r['portion_g'].get(k,'') for k in KINDS]
            for b in r['boxes'] or [None]:
                writer.writerow(header+([b['label'],b['confidence'],*b['xyxy']] if b else ['']*6))
        return out.getvalue().encode('utf-8-sig')

