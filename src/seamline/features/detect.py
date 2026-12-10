"""Deteksi fitur SIFT (RootSIFT) pada foto yang diperkecil; koordinat dikembalikan ke piksel asli."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass
class Features:
    path: str
    size: tuple[int, int]  # (lebar, tinggi) foto asli
    xy: np.ndarray  # (N,2) float32, piksel foto asli
    desc: np.ndarray  # (N,128) float32 RootSIFT

    def __len__(self) -> int:
        return len(self.xy)

    def save(self, out: str) -> None:
        np.savez_compressed(out, path=self.path, size=np.array(self.size), xy=self.xy, desc=self.desc.astype(np.float16))

    @classmethod
    def load(cls, f: str) -> "Features":
        z = np.load(f, allow_pickle=False)
        return cls(str(z["path"]), tuple(int(v) for v in z["size"]), z["xy"], z["desc"].astype(np.float32))


def detect_features(path: str, max_side: int = 2400, max_features: int = 8000) -> Features:
    img = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
    if img is None:
        raise ValueError(f"Tidak bisa membaca foto: {path}")
    h, w = img.shape
    scale = min(1.0, max_side / max(h, w))
    if scale < 1.0:
        img = cv2.resize(img, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    sift = cv2.SIFT_create(nfeatures=max_features)
    kps, desc = sift.detectAndCompute(img, None)
    if desc is None or len(kps) == 0:
        return Features(path, (w, h), np.zeros((0, 2), np.float32), np.zeros((0, 128), np.float32))
    xy = np.array([k.pt for k in kps], np.float32) / scale
    desc = desc / (desc.sum(axis=1, keepdims=True) + 1e-7)  # RootSIFT: L1 lalu akar
    return Features(path, (w, h), xy, np.sqrt(desc).astype(np.float32))
