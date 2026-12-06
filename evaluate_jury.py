import csv,json
from collections import Counter
from pathlib import Path
from competition import report,sha,LOCK
import argparse
parser=argparse.ArgumentParser()
parser.add_argument('--predictions',type=Path,required=True)
parser.add_argument('--annotations',type=Path,required=True)
parser.add_argument('--out',type=Path,required=True)
args=parser.parse_args()
if args.out.exists():parser.error('Use a new output folder')
d=args.out
a=json.loads(args.annotations.read_text(encoding='utf-8-sig'))
out=json.loads(args.predictions.read_text())
frames={p['file']:p for p in out['groups']['batch']}
assert out['lock']==sha(LOCK)
assert len(frames)==len(a['images'])==len(out['groups']['batch'])
assert {x['file_name'].removeprefix('images/') for x in a['images']}==frames.keys()
gt={im['id']:[[] for _ in range(8)] for im in a['images']}
for b in a['annotations']:
    x,y,w,h=b['bbox']
    assert not b['iscrowd'] and w>0 and h>0
    gt[b['image_id']][b['category_id']-1].append((x,y,x+w,y+h))
scenes=[];coco=[];table=[];neg=clean=0
for im in a['images']:
    name=im['file_name'].removeprefix('images/');p=frames[name]
    w,h=p['size'];assert [w,h]==[im['width'],im['height']],name
    g=[[[x/w,y/h,u/w,v/h] for x,y,u,v in boxes] for boxes in gt[im['id']]]
    ranked=[(b['confidence'],b['class_id']-1,b['xyxy_norm']) for b in p['ranked']]
    scenes.append((g,ranked))
    counts=[len(b) for b in g[:4]]
    found=list(p['counts'].values())
    if not sum(counts):neg+=1;clean+=int(not sum(found))
    table.append([name,*counts,*found,int(counts==found)])
    for b in p['boxes']:
        x,y,u,v=b['xyxy_norm'];coco.append(dict(image_id=im['id'],category_id=b['class_id'],score=b['confidence'],bbox=[x*w,y*h,(u-x)*w,(v-y)*h]))
m=report(scenes,out['threshold']);m.update(objects=len(a['annotations']),working_predictions=len(coco),negative=neg,clean_negative=clean)
d.mkdir(parents=True)
for fn,data in [('metrics.json',m),('coco_working.json',coco)]:
    (d/fn).write_text(json.dumps(data,indent=2),encoding='utf-8')
with (d/'counts.csv').open('w',newline='',encoding='utf-8-sig') as f:
    wr=csv.writer(f);wr.writerow(['file']+[mode+'_'+k for mode in ['truth','pred'] for k in ['apple','banana','pear','orange']]+['exact']);wr.writerows(table)
print(json.dumps(m))
