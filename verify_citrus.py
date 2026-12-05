"""Independent ImageNet check for lemon-like regions proposed as oranges."""
import torch
from torchvision.models import MobileNet_V3_Large_Weights, mobilenet_v3_large


class CitrusCheck:
    def __init__(self,path):
        weights=MobileNet_V3_Large_Weights.IMAGENET1K_V2
        self.preprocess=weights.transforms()
        self.lemon=weights.meta["categories"].index("lemon")
        self.model=mobilenet_v3_large(weights=None)
        self.model.load_state_dict(torch.load(path,map_location="cpu",weights_only=True))
        self.model.eval()

    @torch.inference_mode()
    def filter(self,photo,items):
        w,h=photo.size
        ids=[i for i,item in enumerate(items) if item[1] in (3,7)]
        removed=set()
        for offset in range(0,len(ids),8):
            batch=ids[offset:offset+8]
            crops=[]
            for i in batch:
                l,t,r,b=items[i][2]
                # Include nearby context and keep the center crop from removing the peel.
                dx=(r-l)*.12
                dy=(b-t)*.12
                box=(max(0,int((l-dx)*w)),max(0,int((t-dy)*h)),
                     min(w,int((r+dx)*w)+1),min(h,int((b+dy)*h)+1))
                crops.append(self.preprocess(photo.crop(box).resize((256,256))))
            scores=self.model(torch.stack(crops)).softmax(dim=1)
            for i,row in zip(batch,scores):
                if row.argmax().item()==self.lemon and row[self.lemon].item()>=.35:
                    removed.add(i)
        return [item for i,item in enumerate(items) if i not in removed]
