"""Whole-fruit crop verification using fixed ImageNet features and a fitted linear head."""
import csv
from pathlib import Path
from PIL import Image,ImageOps
import torch
import torch.nn.functional as F
from torchvision import transforms
from verify_citrus import CitrusCheck
from select_threshold import targets

ROOT=Path(__file__).resolve().parent
transform=transforms.Compose([transforms.Resize((160,160)),transforms.ToTensor(),
                             transforms.Normalize((.485,.456,.406),(.229,.224,.225))])

def paths(folder,split):
    d=ROOT/folder
    with (d/'sources.csv').open(encoding='utf-8-sig',newline='') as stream:
        return [d/r['file'] for r in csv.DictReader(stream) if r['split']==split]

def crop(im,box):
    w,h=im.size
    a,b,c,d=box
    dx=(c-a)*.12;dy=(d-b)*.12
    return transform(im.crop((max(0,int(w*(a-dx))),max(0,int(h*(b-dy))),
                              min(w,int(w*(c+dx))+1),min(h,int(h*(d+dy))+1))))

@torch.no_grad()
def embed(model,batch):
    return F.normalize(model.features(torch.stack(batch)).mean((2,3)),dim=1)

def train():
    torch.manual_seed(21)
    torch.set_num_threads(2)
    model=CitrusCheck(ROOT/'models/citrus.pth').model
    batch=[];vectors=[];labels=[]
    for path in paths('pilot','train')+paths('orchard','train'):
        with Image.open(path) as image:
            im=ImageOps.exif_transpose(image).convert('RGB')
        truth=targets(path)
        samples=[(min(k,4),box) for k,boxes in enumerate(truth) for box in boxes]
        if not any(truth[:4]):
            samples.extend([(4,(0,0,1,1)),(4,(.18,.18,.82,.82))])
        for k,box in samples:
            batch.append(crop(im,box));labels.append(k)
            if len(batch)>=12:vectors.append(embed(model,batch));batch.clear()
    if batch:vectors.append(embed(model,batch))
    X=torch.cat(vectors);y=torch.tensor(labels)
    linear=torch.nn.Linear(X.size(1),5)
    opt=torch.optim.AdamW(linear.parameters(),lr=.035)
    weights=y.bincount().float().rsqrt()
    for epoch in range(80):
        opt.zero_grad()
        loss=F.cross_entropy(linear(X),y,weight=weights)+.00005*linear.weight.square().sum()
        loss.backward();opt.step()
    torch.save(linear.state_dict(),ROOT/'training/crop_head.pth')
    print(y.bincount(),flush=True)

class CropCheck:
    def __init__(self,model,path):
        self.model=model
        self.head=torch.nn.Linear(960,5)
        self.head.load_state_dict(torch.load(path,weights_only=True,map_location='cpu'))
        self.head.eval()

    @torch.no_grad()
    def probabilities(self,photo,items):
        result=[]
        for i in range(0,len(items),10):
            batch=[crop(photo,box) for _,_,box in items[i:i+10]]
            result.extend(self.head(embed(self.model,batch)).softmax(1).tolist())
        return result

def rescore(items,probs,mode):
    if mode=='raw':return items
    result=[]
    for (s,k,box),p in zip(items,probs):
        j=max(range(4),key=p.__getitem__)
        if mode=='correct' and p[j]>.6 and p[j]>3*p[k]:k=j
        score=(s*p[k])**.5
        result.append((score,k,box))
    return sorted(result,reverse=True)
if __name__=='__main__':train()

