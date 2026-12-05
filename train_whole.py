from train import ROOT,CLASSES
import csv,shutil,json,sys
from ultralytics import YOLO
import torch
def prepare():
    data=ROOT/'training/whole'
    lists=dict(train=[],val=[])
    for folder in ('pilot','field'):
        with (ROOT/folder/'sources.csv').open(encoding='utf-8-sig',newline='') as f:
            for r in csv.DictReader(f):
                split=r['split']
                if split not in lists:continue
                photo=ROOT/folder/r['file']
                src=photo.parent/'labels'/photo.with_suffix('.txt').name
                dest=data/'images'/split/(folder+'_'+photo.name)
                label=data/'labels'/split/dest.with_suffix('.txt').name
                dest.parent.mkdir(parents=True,exist_ok=True)
                label.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(photo,dest)
                label.write_text(''.join(s+'\n' for s in src.read_text(encoding='utf-8-sig').splitlines() if s.strip() and int(s.split()[0])<4))
                lists[split].append(dest.as_posix())
    for k,paths in lists.items():(data/(k+'.txt')).write_text('\n'.join(paths)+'\n',encoding='utf-8')
    config=data/'fruit.yaml'
    config.write_text(f"path: {json.dumps(data.as_posix())}\ntrain: train.txt\nval: val.txt\nnames: {json.dumps(CLASSES[:4])}\n")
    return config
def threads(trainer):torch.set_num_threads(4)
if __name__=='__main__':
    net=YOLO(ROOT/'models/fruit.pt')
    net.add_callback('on_train_start',threads)
    net.train(data=str(prepare()),device='cpu',imgsz=384,batch=6,epochs=7,freeze=11,
        optimizer='AdamW',lr0=.00065,warmup_epochs=.5,workers=0,seed=42,
        mosaic=.3,close_mosaic=2,amp=False,plots=False,project=str(ROOT/'training/runs'),name='whole')

