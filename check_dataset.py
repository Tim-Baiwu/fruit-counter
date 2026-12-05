"""Проверка таблицы источников и YOLO-разметки. Запуск: python check_dataset.py."""
import csv
import argparse
import hashlib
import math
import sys
from collections import Counter
from pathlib import Path

CLASSES = ("apple", "banana", "pear", "orange", "apple_piece", "banana_piece", "pear_piece", "orange_piece")


def read_labels(path):
    counts = Counter()
    for line_no, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            category, *coords = line.split()
            k = int(category)
            x, y, w, h = map(float, coords)
            if not (0 <= k < len(CLASSES) and all(map(math.isfinite, (x, y, w, h)))
                    and 0 < w <= 1 and 0 < h <= 1
                    and w/2 - 1e-6 <= x <= 1 - w/2 + 1e-6
                    and h/2 - 1e-6 <= y <= 1 - h/2 + 1e-6):
                raise ValueError
        except ValueError:
            raise ValueError(f"{path.name}, строка {line_no}: проверь класс и координаты") from None
        counts[CLASSES[k]] += 1
    return counts


def main(root, strict=False):
    totals = {name: Counter() for name in ("весь набор", "train", "val")}
    series_splits = {}
    seen = set()
    errors = []
    hashes = {}
    with (root / "sources.csv").open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            name, split, series = (row[key].strip() for key in ("file", "split", "series"))
            if name in seen or not (root / name).is_file():
                errors.append(f"{name}: повтор записи или отсутствует фото")
                continue
            seen.add(name)
            if strict:
                from PIL import Image
                try:
                    with Image.open(root/name) as source:
                        source.verify()
                    digest=hashlib.sha256((root/name).read_bytes()).hexdigest()
                    if digest in hashes:
                        errors.append(f"{name}: копия {hashes[digest]}")
                    hashes[digest]=name
                except (ValueError,OSError) as exc:
                    errors.append(f"{name}: {exc}")
                if not series or not split or not row.get("source"):
                    errors.append(f"{name}: отсутствует серия, разделение или источник")
            if split and split not in ("train", "val"):
                errors.append(f"{name}: неизвестное разделение {split}")
                continue
            if split and (not series or series_splits.setdefault(series, split) != split):
                errors.append(f"{name}: проверь идентификатор серии и разделение")
            try:
                counts = read_labels(root / "labels" / Path(name).with_suffix(".txt"))
            except (OSError, ValueError) as exc:
                errors.append(str(exc))
                continue
            positive = any(counts[c] for c in CLASSES[:4])
            for group in ["весь набор"] + ([split] if split else []):
                totals[group].update(counts)
                totals[group]["фото"] += 1
                totals[group]["с целыми" if positive else "без целых"] += 1
    for group, photos, positives, negatives, objects in (
        ("весь набор", 200, 160, 40, 60), ("train", 150, 0, 30, 40), ("val", 50, 0, 10, 15)
    ):
        stats = totals[group]
        targets = {"фото": photos, "без целых": negatives, **dict.fromkeys(CLASSES[:4], objects)}
        if positives:
            targets["с целыми"] = positives
        if strict:
            errors.extend(f"{group}: {key}, требуется {value}, есть {stats[key]}"
                          for key,value in targets.items() if stats[key]<value)
        print(group, " | ".join(f"{k}: {stats[k]} (ещё {max(0,v-stats[k])})" for k,v in targets.items()))
        print("  Части:", ", ".join(f"{c}={stats[c]}" for c in CLASSES[4:]))
    for error in errors:
        print(error, file=sys.stderr)
    return int(bool(errors))


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("root",nargs="?",type=Path,default=Path(__file__).resolve().parent/"pilot")
    parser.add_argument("--strict",action="store_true")
    args=parser.parse_args()
    sys.exit(main(args.root,args.strict))
