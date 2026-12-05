"""Choose the working point using only local validation images (IoU 0.50)."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
from ultralytics import YOLO

from check_dataset import CLASSES


def targets(photo):
    path=photo.parent/"labels"/photo.with_suffix(".txt").name
    by_class=[[] for _ in CLASSES]
    for row in path.read_text(encoding="utf-8-sig").splitlines():
        if row.strip():
            k,x,y,w,h=map(float,row.split())
            by_class[int(k)].append((x-w/2,y-h/2,x+w/2,y+h/2))
    return by_class


def iou(a,b):
    intersection=max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))
    union=(a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-intersection
    return intersection/union if union else 0


def score(scenes, threshold):
    totals=np.zeros((8,4), dtype=int)
    for actual,predictions in scenes:
        for k in range(8):
            boxes=[box for conf,cls,box in predictions if cls==k and conf>=threshold]
            available=list(actual[k])
            for box in boxes:
                overlaps=[iou(box,target) for target in available]
                if overlaps and max(overlaps)>=0.5:
                    available.pop(int(np.argmax(overlaps)))
            tp=len(actual[k])-len(available)
            totals[k]+=(tp,len(boxes)-tp,len(available),abs(len(actual[k])-len(boxes)))
    rows=[]
    for k,(tp,fp,fn,error) in enumerate(totals.tolist()):
        rows.append(dict(label=CLASSES[k],tp=tp,fp=fp,fn=fn,precision=tp/max(1,tp+fp),
                         recall=tp/max(1,tp+fn),f1=2*tp/max(1,2*tp+fp+fn),mae=error/len(scenes)))
    return dict(threshold=threshold,macro_f1=sum(r["f1"] for r in rows[:4])/4,
                mae_by_class=sum(r["mae"] for r in rows[:4])/4,classes=rows)


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("weights",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    root=Path(__file__).resolve().parent/"pilot"
    with (root/"sources.csv").open(encoding="utf-8-sig",newline="") as f:
        paths=[root/r["file"] for r in csv.DictReader(f) if r["split"]=="val"]
    model=YOLO(args.weights)
    scenes=[]
    for path in paths:
        boxes=model.predict(path,imgsz=320,device="cpu",conf=0.01,verbose=False)[0].boxes
        predictions=sorted(zip(boxes.conf.tolist(),boxes.cls.tolist(),boxes.xyxyn.tolist()),key=lambda p:-p[0])
        scenes.append((targets(path),predictions))
    results=[score(scenes,t/100) for t in range(5,86,5)]
    best=max(results,key=lambda r:(r["macro_f1"],-r["mae_by_class"]))
    report=dict(weights=str(args.weights),image_size=320,matching_iou=0.5,images=len(paths),
                selection="maximize four-class macro F1, then minimize per-class count MAE",
                best=best,grid=[{k:v for k,v in r.items() if k!="classes"} for r in results])
    args.output.write_text(json.dumps(report,indent=2),encoding="utf-8")
