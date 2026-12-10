"""CRS bebas: terima EPSG, WKT, atau string PROJ. Data PROJ ikut terpasang (offline)."""
from __future__ import annotations

from pyproj import CRS


def parse_crs(text: str | int) -> CRS:
    """'32748', 'EPSG:32748', WKT, atau PROJ string -> CRS. Error jelas bila tidak dikenal."""
    if isinstance(text, int) or str(text).strip().isdigit():
        text = f"EPSG:{int(text)}"
    try:
        return CRS.from_user_input(text)
    except Exception as e:
        raise ValueError(f"CRS tidak dikenali: {text!r} ({e})") from e


def crs_info(crs: CRS) -> dict:
    return {
        "name": crs.name,
        "epsg": crs.to_epsg(),
        "projected": crs.is_projected,
        "unit": crs.axis_info[0].unit_name if crs.axis_info else None,
    }


def suggest_utm(lon: float, lat: float) -> CRS:
    """Saran awal saja (WGS84/UTM zona setempat); pengguna bebas memilih yang lain."""
    zone = int((lon + 180) // 6) + 1
    return CRS.from_epsg((32600 if lat >= 0 else 32700) + zone)
