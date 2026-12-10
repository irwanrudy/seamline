"""Model kamera: pinhole + distorsi radial k1, titik utama tetap di tengah (atau dari XMP DJI)."""
from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
from PIL import Image

from ..photos.exif import PhotoMeta


@dataclass
class Intrinsics:
    f: float  # fokus (piksel)
    cx: float
    cy: float
    k1: float = 0.0
    width: int = 0
    height: int = 0

    @property
    def K(self) -> np.ndarray:
        return np.array([[self.f, 0, self.cx], [0, self.f, self.cy], [0, 0, 1.0]])

    @classmethod
    def from_meta(cls, m: PhotoMeta) -> "Intrinsics":
        """Perkiraan awal. Prioritas: XMP DJI (Calibrated*), lalu fokus setara 35mm dari EXIF."""
        w, h = m.width, m.height
        f, cx, cy = None, w / 2, h / 2
        try:
            with Image.open(m.path) as im:
                xmp = im.info.get("xmp") or b""
            xmp = xmp.decode("utf-8", "ignore") if isinstance(xmp, bytes) else xmp
            g = lambda n: (re.search(rf'{n}="([^"]+)"', xmp) or [None, None])[1]
            if g("CalibratedFocalLength"):
                f = float(g("CalibratedFocalLength"))
                cx = float(g("CalibratedOpticalCenterX") or cx)
                cy = float(g("CalibratedOpticalCenterY") or cy)
        except OSError:
            pass
        if f is None:
            if m.focal_35mm:
                f = m.focal_35mm / 36.0 * max(w, h)  # 36 mm = sisi panjang format 35mm
            else:
                f = 1.2 * max(w, h)  # tebakan kasar bila tak ada info
        return cls(f=f, cx=cx, cy=cy, width=w, height=h)
