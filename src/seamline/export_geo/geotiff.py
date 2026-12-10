"""Tulis raster ke GeoTIFF/COG (kompatibel ArcGIS/QGIS), CRS bebas."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import rasterio
from pyproj import CRS
from rasterio.transform import from_origin


def write_geotiff(path: str | Path, data: np.ndarray, x0: float, y0: float, cell: float,
                  crs: CRS | None, nodata: float | None = None, alpha: np.ndarray | None = None,
                  cog: bool = True, description: str | None = None) -> Path:
    """data: (H,W) atau (H,W,B). x0,y0 = sudut kiri-atas. alpha (H,W) bool/uint8 opsional (untuk RGB: band ke-4).

    cog=True menulis Cloud Optimized GeoTIFF (tile + overview + kompresi) lewat driver COG GDAL.
    """
    path = Path(path)
    arr = data[..., None] if data.ndim == 2 else data
    h, w, nb = arr.shape
    bands = [arr[..., i] for i in range(nb)]
    if alpha is not None:
        bands.append(np.where(alpha, 255, 0).astype(arr.dtype if arr.dtype == np.uint8 else np.uint8))
    count = len(bands)
    profile = dict(width=w, height=h, count=count, dtype=bands[0].dtype, transform=from_origin(x0, y0, cell, cell))
    if crs is not None:
        profile["crs"] = rasterio.crs.CRS.from_wkt(crs.to_wkt())
    if nodata is not None:
        profile["nodata"] = nodata
    tmp = path.with_suffix(".tmp.tif")
    with rasterio.open(tmp, "w", driver="GTiff", tiled=True, blockxsize=256, blockysize=256, compress="deflate", **profile) as dst:
        for i, b in enumerate(bands, 1):
            dst.write(b, i)
        if alpha is not None:
            from rasterio.enums import ColorInterp
            ci = [ColorInterp.red, ColorInterp.green, ColorInterp.blue][:nb] + [ColorInterp.alpha]
            if nb == 3:
                dst.colorinterp = ci
        if description:
            dst.update_tags(DESCRIPTION=description, SOFTWARE="Seamline")
    if cog:
        from rasterio.shutil import copy as rcopy
        rcopy(tmp, path, driver="COG", compress="DEFLATE", overview_resampling="average" if bands[0].dtype == np.uint8 else "nearest")
        tmp.unlink()
    else:
        tmp.replace(path)
    return path
