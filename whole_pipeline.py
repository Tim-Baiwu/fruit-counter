"""Common inference path for validation, control and the web application."""
from fruit_inference import predictions
from crop_check import rescore
from select_threshold import iou

def proposals(model,citrus,photo,size):
    items=[r for r in predictions(model,photo,size,.045) if r[1]<4]
    return citrus.filter(photo,items)

def finish(items,probs,mode,threshold):
    result=[]
    for item in rescore(items,probs,mode):
        if item[0]<threshold:continue
        if mode=='correct' and any(item[1]==r[1] and iou(item[2],r[2])>.70 for r in result):continue
        result.append(item)
    return result


def combine(items):
    accepted=[]
    for item in sorted(items,key=lambda r:-r[0]):
        if all(iou(item[2],v[2])<.55 for v in accepted):
            accepted.append(item)
    return accepted

