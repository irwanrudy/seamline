"""Proyek Seamline = satu folder + project.db (SQLite). Menyimpan foto, QC, AOI, CRS, log langkah."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from .. import __version__
from ..photos.exif import PhotoMeta
from ..photos.qc import QCReport

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS photos (
  path TEXT PRIMARY KEY, width INT, height INT, make TEXT, model TEXT, taken_at TEXT,
  lat REAL, lon REAL, alt REAL, rel_alt REAL, focal_mm REAL, focal_35mm REAL,
  yaw REAL, pitch REAL, roll REAL,
  blur_score REAL, mean_gray REAL, clipped REAL, issues TEXT DEFAULT '[]');
CREATE TABLE IF NOT EXISTS aoi (id INTEGER PRIMARY KEY, ring TEXT);
CREATE TABLE IF NOT EXISTS matches (i INT, j INT, n_raw INT, n_inliers INT, PRIMARY KEY (i, j));
CREATE TABLE IF NOT EXISTS patches (id INTEGER PRIMARY KEY, photo INT, ring TEXT);
CREATE TABLE IF NOT EXISTS log (id INTEGER PRIMARY KEY, at TEXT, step TEXT, params TEXT, version TEXT);
"""


class Project:
    def __init__(self, folder: str | Path):
        self.folder = Path(folder)
        self.db = sqlite3.connect(self.folder / "project.db")
        self.db.executescript(SCHEMA)

    @classmethod
    def create(cls, folder: str | Path, name: str, crs: str | None = None) -> "Project":
        folder = Path(folder)
        if (folder / "project.db").exists():
            raise FileExistsError(f"Proyek sudah ada di {folder}")
        for sub in ("work", "products"):
            (folder / sub).mkdir(parents=True, exist_ok=True)
        p = cls(folder)
        p.set("name", name)
        if crs:
            p.set_crs(crs)
        p.log("create", {"name": name})
        return p

    @classmethod
    def open(cls, folder: str | Path) -> "Project":
        if not (Path(folder) / "project.db").exists():
            raise FileNotFoundError(f"Bukan folder proyek Seamline: {folder}")
        return cls(folder)

    # --- meta -------------------------------------------------------
    def get(self, key: str, default=None):
        r = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return r[0] if r else default

    def set(self, key: str, value: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, value))
        self.db.commit()

    def set_crs(self, text: str) -> None:
        from .crs import parse_crs
        self.set("crs_wkt", parse_crs(text).to_wkt())

    def crs(self):
        from .crs import parse_crs
        w = self.get("crs_wkt")
        return parse_crs(w) if w else None

    # --- foto & QC ---------------------------------------------------
    def save_photos(self, metas: list[PhotoMeta], report: QCReport | None = None) -> None:
        qcs = {q.path: q for q in report.photos} if report else {}
        for m in metas:
            d = m.to_dict()
            q = qcs.get(m.path)
            d.update(blur_score=q.blur_score if q else None, mean_gray=q.mean_gray if q else None,
                     clipped=q.clipped if q else None, issues=json.dumps(q.issues if q else []))
            cols = ",".join(d)
            self.db.execute(
                f"INSERT OR REPLACE INTO photos ({cols}) VALUES ({','.join('?' * len(d))})",
                list(d.values()))
        self.db.commit()
        self.log("import_photos", {"n": len(metas)})

    def photos(self) -> list[dict]:
        self.db.row_factory = sqlite3.Row
        try:
            rows = [dict(r) for r in self.db.execute("SELECT * FROM photos ORDER BY path")]
        finally:
            self.db.row_factory = None
        for r in rows:
            r["issues"] = json.loads(r["issues"])
        return rows

    # --- hasil matching ---------------------------------------------
    def save_matches(self, rows: list[tuple[int, int, int, int]]) -> None:
        self.db.execute("DELETE FROM matches")
        self.db.executemany("INSERT INTO matches VALUES (?,?,?,?)", rows)
        self.db.commit()

    def matches(self) -> list[tuple[int, int, int, int]]:
        return list(self.db.execute("SELECT i, j, n_raw, n_inliers FROM matches ORDER BY i, j"))

    # --- patch seamline ----------------------------------------------
    def add_patch(self, photo: int, ring) -> int:
        cur = self.db.execute("INSERT INTO patches (photo, ring) VALUES (?,?)", (photo, json.dumps(ring)))
        self.db.commit()
        self.log("add_patch", {"photo": photo, "n": len(ring)})
        return cur.lastrowid

    def patch_rows(self):
        return [(r[0], r[1], json.loads(r[2])) for r in self.db.execute("SELECT id, photo, ring FROM patches ORDER BY id")]

    def patches(self):
        import numpy as np
        return [(f, np.array(r, float)) for _, f, r in self.patch_rows()]

    def delete_patch(self, pid: int) -> None:
        self.db.execute("DELETE FROM patches WHERE id=?", (pid,))
        self.db.commit()
        self.log("delete_patch", {"id": pid})

    # --- AOI ---------------------------------------------------------
    def set_aoi(self, rings) -> None:
        self.db.execute("DELETE FROM aoi")
        for r in rings:
            self.db.execute("INSERT INTO aoi (ring) VALUES (?)", (json.dumps(r),))
        self.db.commit()
        self.log("set_aoi", {"n_rings": len(rings)})

    def aoi(self):
        return [[tuple(p) for p in json.loads(r[0])] for r in self.db.execute("SELECT ring FROM aoi ORDER BY id")]

    # --- log ---------------------------------------------------------
    def log(self, step: str, params: dict) -> None:
        self.db.execute("INSERT INTO log (at, step, params, version) VALUES (?,?,?,?)",
                        (datetime.now().isoformat(timespec="seconds"), step, json.dumps(params), __version__))
        self.db.commit()

    def history(self) -> list[tuple]:
        return list(self.db.execute("SELECT at, step, params FROM log ORDER BY id"))

    def close(self) -> None:
        self.db.close()
