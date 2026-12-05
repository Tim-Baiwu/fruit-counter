"""Shared inference for the app and model comparison."""
from select_threshold import iou
from check_dataset import CLASSES


def predictions(model, photo, size, threshold):
    result = model.predict(photo, imgsz=size, conf=threshold, device="cpu", verbose=False)[0]
    return [(score,CLASSES.index(result.names[int(k)]),xy)
            for score,k,xy in zip(result.boxes.conf.tolist(),result.boxes.cls.tolist(),result.boxes.xyxyn.tolist())
            if result.names[int(k)] in CLASSES]


def supplement(specialized, generic):
    """Fill unmatched locations only. Whole-fruit fallback cannot override part labels."""
    accepted=list(specialized)
    for item in sorted(generic, key=lambda r:-r[0]):
        if all(iou(item[2],other[2])<.45 for other in accepted):
            accepted.append(item)
    return accepted
