"""TensorFlow Lite inference service for FieldEcho rice leaf disease classification."""

from __future__ import annotations

import base64
import io
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
import tensorflow as tf

ROOT_DIR = Path(__file__).resolve().parent.parent
MODEL_DIR = ROOT_DIR / "models" / "rice_v1"
DEFAULT_MODEL_PATH = MODEL_DIR / "rice_leaf_classifier_fp16.tflite"

DISEASE_ADVISORIES: dict[str, dict[str, str]] = {
    "bacterial_leaf_blight": {
        "severity": "High",
        "summary": "Bacterial Leaf Blight (Xanthomonas oryzae).",
        "action": "Drain excess standing water, avoid excess nitrogen fertilizer, and isolate heavily infected patches.",
    },
    "bacterial_leaf_streak": {
        "severity": "High",
        "summary": "Bacterial Leaf Streak (Xanthomonas oryzae pv. oryzicola).",
        "action": "Avoid overhead splashing/flooding, balance nitrogen levels, and monitor surrounding tillers.",
    },
    "bacterial_panicle_blight": {
        "severity": "High",
        "summary": "Bacterial Panicle Blight (Burkholderia glumae).",
        "action": "Remove severely affected panicles, avoid late excess nitrogen, and use clean seed next cycle.",
    },
    "blast": {
        "severity": "High",
        "summary": "Rice Blast (Magnaporthe oryzae).",
        "action": "Inspect nearby tillers for diamond-shaped lesions; apply targeted fungicide if spread exceeds threshold.",
    },
    "brown_spot": {
        "severity": "Moderate",
        "summary": "Brown Spot (Bipolaris oryzae).",
        "action": "Check soil potassium/nitrogen balance and water stress; treat seed or apply foliar nutrient/fungicide.",
    },
    "downy_mildew": {
        "severity": "Moderate",
        "summary": "Rice Downy Mildew (Sclerophthora macrospora).",
        "action": "Improve field drainage, remove stunted/chlorotic plants, and avoid prolonged submergence.",
    },
    "hispa": {
        "severity": "Moderate",
        "summary": "Rice Hispa (Dicladispa armigera) leaf scraping damage.",
        "action": "Inspect for adult beetles/grubs, trim heavily mined leaf tips, and apply targeted control if threshold exceeded.",
    },
    "normal": {
        "severity": "Healthy",
        "summary": "Healthy Rice Leaf — no disease symptoms detected.",
        "action": "Continue routine scouting and standard irrigation/nutrient schedule.",
    },
    "tungro": {
        "severity": "Critical",
        "summary": "Rice Tungro Virus (transmitted by green leafhoppers).",
        "action": "Control leafhopper vectors immediately and rogue infected hills to prevent rapid field-wide spread.",
    },
    # Legacy 4-class model keys
    "Bacterialblight": {
        "severity": "High",
        "summary": "Bacterial Leaf Blight (Xanthomonas oryzae).",
        "action": "Drain excess standing water, avoid excess nitrogen fertilizer, and isolate heavily infected patches.",
    },
    "Blast": {
        "severity": "High",
        "summary": "Rice Blast (Magnaporthe oryzae).",
        "action": "Inspect nearby tillers for diamond-shaped lesions; apply targeted fungicide if spread exceeds threshold.",
    },
    "Brownspot": {
        "severity": "Moderate",
        "summary": "Brown Spot (Bipolaris oryzae).",
        "action": "Check soil potassium/nitrogen balance and water stress; treat seed or apply foliar nutrient/fungicide.",
    },
    "Tungro": {
        "severity": "Critical",
        "summary": "Rice Tungro Virus (transmitted by green leafhoppers).",
        "action": "Control leafhopper vectors immediately and rogue infected hills to prevent rapid field-wide spread.",
    },
}


class RiceDiseaseModelService:
    """Thread-safe wrapper around the exported TFLite rice leaf classifier."""

    def __init__(
        self,
        model_path: Path | None = None,
        labels_path: Path | None = None,
        info_path: Path | None = None,
    ) -> None:
        if model_path is None:
            env_model = os.getenv("MODEL_PATH", "").strip()
            if env_model:
                candidate = Path(env_model)
                model_path = candidate if candidate.is_absolute() else ROOT_DIR / candidate
            else:
                model_path = DEFAULT_MODEL_PATH
        self.model_path = model_path
        self.labels_path = labels_path or (model_path.parent / "labels.txt")
        self.info_path = info_path or (model_path.parent / "model_info.json")
        self._lock = threading.Lock()

        self.labels = [
            line.strip()
            for line in self.labels_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        self.model_info: dict[str, Any] = (
            json.loads(self.info_path.read_text(encoding="utf-8"))
            if self.info_path.exists()
            else {"input_shape": [1, 256, 256, 3]}
        )

        self.interpreter = tf.lite.Interpreter(model_path=str(self.model_path))
        self.interpreter.allocate_tensors()
        self.input_details = self.interpreter.get_input_details()
        self.output_details = self.interpreter.get_output_details()

        input_shape = self.input_details[0]["shape"]
        self.input_height = int(input_shape[1])
        self.input_width = int(input_shape[2])

    @staticmethod
    def crop_image(
        image: Image.Image,
        crop: dict[str, float] | None = None,
    ) -> Image.Image:
        """Crop a PIL image using normalized [0..1] coordinates {x, y, width, height}."""
        rgb = image.convert("RGB")
        if not crop:
            return rgb

        w, h = rgb.size
        x = max(0.0, min(1.0, float(crop.get("x", 0.0))))
        y = max(0.0, min(1.0, float(crop.get("y", 0.0))))
        cw = max(0.05, min(1.0 - x, float(crop.get("width", 1.0))))
        ch = max(0.05, min(1.0 - y, float(crop.get("height", 1.0))))

        left = int(round(x * w))
        top = int(round(y * h))
        right = max(left + 8, int(round((x + cw) * w)))
        bottom = max(top + 8, int(round((y + ch) * h)))
        return rgb.crop((left, top, min(w, right), min(h, bottom)))

    def predict(
        self,
        image_bytes: bytes,
        crop: dict[str, float] | None = None,
        confidence_threshold: float = 0.60,
    ) -> dict[str, Any]:
        """Crop (optional) and classify a rice leaf image."""
        t0 = time.perf_counter()
        pil_img = Image.open(io.BytesIO(image_bytes))
        cropped = self.crop_image(pil_img, crop)

        # Save cropped preview as JPEG bytes & base64 for dashboard + Telegram
        buf = io.BytesIO()
        cropped.save(buf, format="JPEG", quality=90)
        cropped_bytes = buf.getvalue()
        cropped_b64 = base64.b64encode(cropped_bytes).decode("ascii")

        # Exact preprocessing from model_info.json:
        # Bilinear resize to [256, 256], RGB float32 in [0, 255] (NO /255.0)
        resized = cropped.resize(
            (self.input_width, self.input_height),
            Image.Resampling.BILINEAR,
        )
        arr = np.asarray(resized, dtype=np.float32)
        input_tensor = np.expand_dims(arr, axis=0)

        with self._lock:
            self.interpreter.set_tensor(self.input_details[0]["index"], input_tensor)
            self.interpreter.invoke()
            probs = self.interpreter.get_tensor(self.output_details[0]["index"])[0]

        probs_list = [float(p) for p in probs]
        ranked = sorted(
            [
                {"label": label, "confidence": round(prob, 4)}
                for label, prob in zip(self.labels, probs_list)
            ],
            key=lambda item: item["confidence"],
            reverse=True,
        )

        top = ranked[0]
        is_uncertain = top["confidence"] < confidence_threshold
        advisory = (
            {
                "severity": "Uncertain",
                "summary": "Low confidence — may be a healthy leaf, background, or unclear angle.",
                "action": "Zoom/crop closer onto a single leaf or recapture in better lighting.",
            }
            if is_uncertain
            else DISEASE_ADVISORIES.get(
                top["label"],
                {"severity": "Unknown", "summary": top["label"], "action": "Inspect field manually."},
            )
        )

        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
        return {
            "top_label": "Uncertain" if is_uncertain else top["label"],
            "raw_top_label": top["label"],
            "top_confidence": top["confidence"],
            "is_uncertain": is_uncertain,
            "threshold": confidence_threshold,
            "probabilities": ranked,
            "advisory": advisory,
            "cropped_size": {"width": cropped.width, "height": cropped.height},
            "cropped_image_b64": f"data:image/jpeg;base64,{cropped_b64}",
            "cropped_bytes": cropped_bytes,
            "inference_ms": elapsed_ms,
        }
