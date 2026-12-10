"""Baca EXIF + XMP dari foto drone (DJI/Autel) tanpa internet."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path

from PIL import Image

GPS_IFD, EXIF_IFD = 0x8825, 0x8769
PHOTO_EXT = {".jpg", ".jpeg", ".tif", ".tiff"}


@dataclass
class PhotoMeta:
    path: str
    width: int = 0
    height: int = 0
    make: str | None = None
    model: str | None = None
    taken_at: str | None = None  # ISO 8601, waktu lokal kamera
    lat: float | None = None  # derajat desimal WGS84
    lon: float | None = None
    alt: float | None = None  # tinggi GPS (m)
    rel_alt: float | None = None  # tinggi relatif dari titik take-off (XMP DJI)
    focal_mm: float | None = None
    focal_35mm: float | None = None
    yaw: float | None = None  # arah gimbal/drone (XMP), derajat
    pitch: float | None = None
    roll: float | None = None

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def has_gps(self) -> bool:
        return self.lat is not None and self.lon is not None


def _num(v) -> float | None:
    """Angka valid, atau None. NaN/inf (mis. GPS 0/0 di foto tanpa fix) dianggap kosong."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _dms(dms, ref) -> float | None:
    try:
        d, m, s = (float(x) for x in dms)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(x) for x in (d, m, s)):
        return None
    val = d + m / 60 + s / 3600
    if isinstance(ref, bytes):
        ref = ref.decode(errors="ignore")
    return -val if ref in ("S", "W") else val


def _xmp_value(xmp: str, names: tuple[str, ...]) -> float | None:
    for n in names:
        m = re.search(rf'{n}\s*=\s*"([^"]+)"', xmp) or re.search(
            rf"<[\w:]*{n}>([^<]+)<", xmp
        )
        if m:
            v = _num(m.group(1).replace("+", ""))
            if v is not None:
                return v
    return None


def read_photo_meta(path: str | Path) -> PhotoMeta:
    path = Path(path)
    with Image.open(path) as im:
        meta = PhotoMeta(path=str(path), width=im.width, height=im.height)
        exif = im.getexif()
        xmp = im.info.get("xmp") or b""
        if isinstance(xmp, bytes):
            xmp = xmp.decode("utf-8", errors="ignore")
    meta.make = (exif.get(0x010F) or "").strip() or None
    meta.model = (exif.get(0x0110) or "").strip() or None
    ex = exif.get_ifd(EXIF_IFD)
    gps = exif.get_ifd(GPS_IFD)

    raw_t = ex.get(0x9003) or exif.get(0x0132)
    if raw_t:
        try:
            meta.taken_at = datetime.strptime(str(raw_t), "%Y:%m:%d %H:%M:%S").isoformat()
        except ValueError:
            pass
    meta.focal_mm = _num(ex.get(0x920A))
    meta.focal_35mm = _num(ex.get(0xA405))

    if 2 in gps and 4 in gps:
        meta.lat = _dms(gps.get(2), gps.get(1))
        meta.lon = _dms(gps.get(4), gps.get(3))
    alt = _num(gps.get(6))
    if alt is not None:
        below = gps.get(5)
        meta.alt = -alt if below in (1, b"\x01") else alt

    meta.rel_alt = _xmp_value(xmp, ("RelativeAltitude",))
    if meta.alt is None:
        meta.alt = _xmp_value(xmp, ("AbsoluteAltitude",))
    meta.yaw = _xmp_value(xmp, ("GimbalYawDegree", "FlightYawDegree", "Yaw"))
    meta.pitch = _xmp_value(xmp, ("GimbalPitchDegree", "Pitch"))
    meta.roll = _xmp_value(xmp, ("GimbalRollDegree", "Roll"))
    return meta


def find_photos(folder: str | Path) -> list[Path]:
    folder = Path(folder)
    return sorted(
        p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in PHOTO_EXT
    )
