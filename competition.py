"""Freeze current inference, evaluate local splits or process a folder."""
import argparse,hashlib,json,platform,sys
from datetime import datetime,timezone
from importlib.metadata import version
from pathlib import Path
from PIL import Image,ImageOps
from app import Detector,ROOT
from select_threshold import targets,score,iou
from crop_check import paths
from check_dataset import CLASSES
import torch
LOCK=ROOT/'competition_lock.json'
def fingerprint():
    files='competition.py app.py history_api.py scene_store.py fruit_inference.py whole_pipeline.py crop_check.py verify_citrus.py select_threshold.py check_dataset.py detector_config.json requirements-training.txt'.split()+[p.relative_to(ROOT).as_posix() for p in (ROOT/'models').glob('*') if p.is_file()]
    return {p:sha(ROOT/p) for p in files}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(path,obj):
    with path.open('x',encoding='utf-8') as f:json.dump(obj,f,ensure_ascii=False,indent=2,allow_nan=False)
def ap(scenes,k,t):
    truth=[list(g[k]) for g,_ in scenes];n=sum(map(len,truth))
    if not n:return None
    ranked=[(s,j,b) for j,(_,pred) in enumerate(scenes) for s,c,b in pred if c==k]
    hits=0;curve=[]
    for rank,(_,j,b) in enumerate(sorted(ranked,key=lambda x:-x[0]),1):
        vals=[iou(b,v) for v in truth[j]]
        if vals and max(vals)>=t:
            truth[j].pop(vals.index(max(vals)));hits+=1
        curve.append((hits/n,hits/rank))
    return sum(max((p for r,p in curve if r>=q/100),default=0) for q in range(101))/101
def report(scenes,threshold):
    r=score(scenes,threshold);r['classes']=r['classes'][:4]
    aps=[[ap(scenes,k,t/100) for t in range(50,96,5)] for k in range(4)]
    aps=[a for a in aps if a[0] is not None]
    r.update(map50=sum(a[0] for a in aps)/len(aps),map50_95=sum(sum(a)/10 for a in aps)/len(aps))
    err=exact=0
    for g,p in scenes:
        x=[len(b) for b in g[:4]];y=[sum(c==k and s>=threshold for s,c,_ in p) for k in range(4)]
        exact+=x==y;err+=abs(sum(x)-sum(y))
    return dict(**r,images=len(scenes),exact_four=exact,total_count_mae=err/len(scenes))
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['freeze','local','folder'])
    parser.add_argument('--input',type=Path);parser.add_argument('--out',type=Path);parser.add_argument('--expected',type=int,default=100)
    a=parser.parse_args()
    env={p:version(p) for p in ['torch','torchvision','ultralytics','numpy','Pillow','opencv-python']}
    if a.mode=='freeze':
        Detector()
        write(LOCK,dict(utc=datetime.now(timezone.utc).isoformat(),files=fingerprint(),environment=env,config=json.loads((ROOT/'detector_config.json').read_text('utf-8'))));return
    lock=json.loads(LOCK.read_text('utf-8'))
    if lock['files']!=fingerprint() or env!=lock['environment']:raise ValueError('Frozen files or environment changed')
    if not a.out or a.out.exists():parser.error('Provide a new --out directory')
    local=a.mode=='local'
    if local:groups={d:(ROOT/d,paths(d,split)) for d,split in [('pilot','val'),('orchard','val'),('round2_control','test')]}
    else:
        if not a.input or not a.input.is_dir():parser.error('Provide --input folder')
        files=sorted(p for p in a.input.rglob('*') if p.is_file() and p.suffix.lower() in ('.jpeg','.jpg','.png'))
        if not files or len(files)!=a.expected:parser.error(f'Found {len(files)}, expected {a.expected}')
        groups={'batch':(a.input,files)}
    det=Detector();threshold=det.whole['threshold']
    # Keep all post-verifier scores to compute AP, apply frozen threshold to working output.
    det.whole['threshold']=0
    results={};metrics={}
    for name,(root,files) in groups.items():
        frames=[];scenes=[]
        for p in files:
            with Image.open(p) as im:photo=ImageOps.exif_transpose(im).convert('RGB')
            pred=sorted((v for v in det.recognize(photo) if v[1]<4),key=lambda x:-x[0])
            boxes=[dict(class_id=k+1,label=CLASSES[k],confidence=s,xyxy_norm=b) for s,k,b in pred]
            working=[b for b in boxes if b['confidence']>=threshold]
            frames.append(dict(file=p.relative_to(root).as_posix(),sha256=sha(p),size=photo.size,boxes=working,ranked=boxes,counts={c:sum(b['label']==c for b in working) for c in CLASSES[:4]}))
            if local:scenes.append((targets(p),pred))
        results[name]=frames
        if local:metrics[name]=report(scenes,threshold)
    if fingerprint()!=lock['files']:raise RuntimeError('Files changed during run')
    a.out.mkdir(parents=True)
    write(a.out/'predictions.json',dict(lock=sha(LOCK),threshold=threshold,groups=results))
    if local:write(a.out/'metrics.json',metrics)
if __name__=='__main__':main()

