"""Train a local detector using the split recorded in pilot/sources.csv."""
import argparse
import csv
import json
from pathlib import Path
from shutil import copyfile

from check_dataset import CLASSES, read_labels

ROOT = Path(__file__).resolve().parent


def fingerprint(path):
    """64-bit horizontal difference hash for resized-image duplicate screening."""
    from PIL import Image
    with Image.open(path) as image:
        data = image.convert("RGBA").convert("L").resize((9, 8)).tobytes()
    return sum((data[i] > data[i+1]) << (i-i//9) for i in range(72) if i%9 != 8)


def prepare(public=False, focus_pieces=False):
    dataset = ROOT / "training" / ("pieces" if focus_pieces else "combined" if public else "dataset")
    with (ROOT / "pilot/sources.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    groups = {}
    lists = {"train": [], "val": []}
    for row in rows:
        split, series = row["split"], row["series"]
        if split not in lists or not series or groups.setdefault(series, split) != split:
            raise ValueError(f"Проверь split и series: {row['file']}")
        photo = ROOT / "pilot" / row["file"]
        labels = photo.parent / "labels" / photo.with_suffix(".txt").name
        counts = read_labels(labels)
        for kind, src in (("images", photo), ("labels", labels)):
            dest = dataset / kind / split / src.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            copyfile(src, dest)
        lists[split].append((dataset / "images" / split / photo.name).as_posix())
        if focus_pieces and split == "train" and any(counts[k] for k in CLASSES[4:]):
            lists[split].extend([lists[split][-1]] * 4)
    if public:
        seen = [fingerprint(p) for paths in lists.values() for p in paths]
        accepted = 0
        for photo in sorted((ROOT/"training/public/images/train").glob("*.jpg")):
            sig = fingerprint(photo)
            if any((sig ^ old).bit_count() <= 7 for old in seen):
                continue
            read_labels(ROOT/"training/public/labels/train"/photo.with_suffix(".txt").name)
            lists["train"].append(photo.as_posix())
            seen.append(sig)
            accepted += 1
        if not accepted:
            raise ValueError("Сначала подготовь публичный набор командой python import_public.py")
        print(f"Public training images added: {accepted}", flush=True)
    for split, paths in lists.items():
        if not paths:
            raise ValueError(f"Пустая выборка: {split}")
        (dataset / f"{split}.txt").write_text("\n".join(paths)+"\n", encoding="utf-8")
    config = dataset / "fruit.yaml"
    config.write_text(f"path: {json.dumps(dataset.as_posix())}\ntrain: train.txt\nval: val.txt\nnames: {json.dumps(CLASSES)}\n", encoding="utf-8")
    return config


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--model", default="yolo11n.pt")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--public", action="store_true")
    parser.add_argument("--focus-pieces", action="store_true")
    parser.add_argument("--fresh-s", action="store_true",
                        help="Дообучить исходную COCO YOLO11s на восьми классах, размер входа 448")
    args = parser.parse_args()
    config = prepare(args.public,args.focus_pieces)
    if not args.prepare_only:
        from ultralytics import YOLO
        if args.fresh_s:
            YOLO(str(ROOT/"training/yolo11s.pt")).train(
                data=str(config),epochs=args.epochs,imgsz=448,batch=4,workers=0,device="cpu",
                freeze=8,seed=42,mosaic=.35,close_mosaic=2,plots=False,amp=False,
                project=str(ROOT/"training/runs"),name="fresh_s")
        else:
            YOLO(args.model).train(data=str(config), epochs=args.epochs, imgsz=320,
                               batch=2, workers=0, device="cpu", seed=42,
                               project=str(ROOT / "training/runs"), name="pieces" if args.focus_pieces else "combined" if args.public else "pilot",
                               plots=False, amp=False, mosaic=0)
