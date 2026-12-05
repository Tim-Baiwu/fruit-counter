"""Local fruit detector UI. Start with python app.py."""
import argparse
import base64
import hashlib
import io
import json
import os
import threading
from history_api import server_for,DEFAULT_DB
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from PIL.Image import open as open_image

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("YOLO_CONFIG_DIR", str(ROOT / ".model-settings"))
os.environ.setdefault("YOLO_OFFLINE", "true")
from ultralytics import YOLO
from fruit_inference import predictions
from verify_citrus import CitrusCheck
from whole_pipeline import finish
from crop_check import CropCheck



class Detector:
    def __init__(self, config_path="detector_config.json"):
        self.config = json.loads((ROOT / config_path).read_text("utf-8"))
        self.config_hash = hashlib.sha256(json.dumps(self.config,sort_keys=True).encode()).hexdigest()
        weights = ROOT / self.config["weights"]
        if hashlib.sha256(weights.read_bytes()).hexdigest() != self.config["sha256"]:
            raise RuntimeError("Контрольная сумма весов отличается от конфигурации")
        self.model = YOLO(weights)
        if list(self.model.names.values()) != self.config["classes"]:
            raise RuntimeError("Порядок классов модели отличается от конфигурации")
        citrus = self.config["citrus_check"]
        extra_weights = ROOT / citrus["weights"]
        if hashlib.sha256(extra_weights.read_bytes()).hexdigest() != citrus["sha256"]:
            raise RuntimeError("Контрольная сумма весов проверки цитрусовых отличается от конфигурации")
        self.citrus = CitrusCheck(extra_weights)
        self.whole = self.config.get("whole")
        if self.whole:
            cfg = self.whole
            self.whole_models = []
            for entry in cfg["models"]:
                path = ROOT / entry["weights"]
                if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
                    raise RuntimeError("Контрольная сумма весов для целых плодов отличается")
                model = self.model if path == weights else YOLO(path)
                self.whole_models.append((model, entry["size"]))
            if cfg["mode"] != "raw":
                path = ROOT / cfg["head"]
                if hashlib.sha256(path.read_bytes()).hexdigest() != cfg["head_sha256"]:
                    raise RuntimeError("Контрольная сумма весов классификатора отличается")
                if cfg.get("encoder") == "dino":
                    from dino_fruit import DinoCheck
                    encoder = ROOT / cfg["encoder_path"]
                    if hashlib.sha256(encoder.read_bytes()).hexdigest() != cfg["encoder_sha256"]:
                        raise RuntimeError("Контрольная сумма DINOv2 отличается")
                    self.checker = DinoCheck(encoder,path)
                else:
                    self.checker = CropCheck(self.citrus.model, path)
        self.lock = threading.Lock()

    def recognize(self, photo):
        cfg = self.whole
        if not cfg:
            return self.citrus.filter(photo, predictions(self.model,photo,self.config["imgsz"],self.config["confidence"]))
        # Preserve the original inference parameters for optional pieces.
        reuse = any(model is self.model and size == self.config["imgsz"] for model,size in self.whole_models)
        threshold = min(.045,self.config["confidence"]) if reuse else self.config["confidence"]
        original = predictions(self.model,photo,self.config["imgsz"],threshold)
        pieces = self.citrus.filter(photo, [r for r in original if r[1]>=4 and r[0]>=self.config["confidence"]])
        from whole_pipeline import proposals, combine
        found = []
        for model,size in self.whole_models:
            if model is self.model and size == self.config["imgsz"]:
                candidates = self.citrus.filter(photo, [r for r in original if r[1]<4 and r[0]>=.045])
            else:
                candidates = proposals(model,self.citrus,photo,size)
            probs = self.checker.probabilities(photo,candidates) if cfg["mode"]!="raw" else None
            found.extend(finish(candidates,probs,cfg["mode"],cfg["threshold"]))
        if len(self.whole_models)>1:
            found = combine(found)
        return found + pieces

    def detect(self, raw):
        try:
            with open_image(io.BytesIO(raw)) as source:
                if source.format not in {"JPEG", "PNG"} or source.width * source.height > 32_000_000:
                    raise ValueError("Нужен JPEG или PNG до 32 мегапикселей.")
                photo = ImageOps.exif_transpose(source).convert("RGB")
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
            raise ValueError("Не удалось прочитать изображение. Выбери JPEG или PNG.") from exc
        with self.lock:
            items = self.recognize(photo)
        boxes = [{"label":self.config["classes"][k], "confidence":score, "xyxy":coords}
                 for score,k,coords in items]
        source_size = photo.size
        photo.thumbnail((1600,1600))
        preview = io.BytesIO()
        photo.save(preview, format="JPEG", quality=90)
        return {"boxes": boxes, "threshold":(self.whole or {}).get("threshold",self.config["confidence"]),
                "piece_threshold":self.config["confidence"], "size":photo.size,
                "model":self.config["display_name"], "source_size":source_size,"config_sha256":self.config_hash,
                "preview":"data:image/jpeg;base64," + base64.b64encode(preview.getvalue()).decode("ascii")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--config",default="detector_config.json")
    parser.add_argument("--db",type=Path,default=DEFAULT_DB)
    args = parser.parse_args()
    with server_for(Detector(args.config),args.port,args.db) as server:
        print(f"http://127.0.0.1:{server.server_port}",flush=True)
        server.serve_forever()




