"""Benchmark alur Seamline pada dataset sintetis: waktu + memori puncak per tahap, galat DSM vs kebenaran dasar.

    python bench/run.py data_dir work_dir [--tahap fitur,sfm,...] [--json hasil.json]

data_dir berisi foto + truth.npz dari bench/synth.py. Tiap tahap dijalankan di proses terpisah supaya
memori puncak (RSS) terukur per tahap.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

STAGES = ["baru", "impor", "fitur", "sfm", "georef", "dsm", "orto", "ekspor"]

CHILD = ("import resource,sys;from seamline.cli import main;r=main(sys.argv[1:]);"
         "print('MAXRSS_MB',resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024);sys.exit(r)")


def run_stage(argv: list[str]) -> dict:
    t = time.time()
    p = subprocess.run([sys.executable, "-c", CHILD, *argv], capture_output=True, text=True)
    dt = time.time() - t
    rss = 0
    for line in p.stdout.splitlines():
        if line.startswith("MAXRSS_MB"):
            rss = int(line.split()[1])
    return {"cmd": argv[0], "sec": round(dt, 1), "rss_mb": rss, "rc": p.returncode, "out": p.stdout, "err": p.stderr[-2000:]}


def dsm_error(proj: Path, truth_f: Path) -> dict | None:
    z = np.load(proj / "work" / "dsm.npz")
    if not bool(z["georeferenced"]):
        return None
    t = np.load(truth_f)
    th, res = t["h"], float(t["res"])
    zz = z["z"]
    H, W = zz.shape
    xs = float(z["x0"]) + (np.arange(W) + 0.5) * float(z["cell"]) - float(t["E0"])
    ys = float(z["y0"]) - (np.arange(H) + 0.5) * float(z["cell"]) - float(t["N0"])
    gx, gy = np.meshgrid(xs, ys)
    c = np.floor(gx / res).astype(int)
    r = np.floor((float(t["size"]) - gy) / res).astype(int)
    ok = np.isfinite(zz) & (c >= 0) & (c < th.shape[1]) & (r >= 0) & (r < th.shape[0])
    if not ok.any():
        return {"n": 0}
    d = zz[ok] - th[r[ok], c[ok]]
    # penyelarasan sistematik (offset z) dilaporkan terpisah dari galat acak
    return {"n": int(ok.sum()), "bias_m": round(float(np.median(d)), 3),
            "rmse_m": round(float(np.sqrt((d ** 2).mean())), 3),
            "mad_m": round(float(np.median(np.abs(d - np.median(d)))), 3),
            "p95_abs_m": round(float(np.percentile(np.abs(d - np.median(d)), 95)), 3),
            "terisi": round(float(np.isfinite(zz).mean()), 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data")
    ap.add_argument("work")
    ap.add_argument("--tahap", default=",".join(STAGES))
    ap.add_argument("--json")
    ap.add_argument("--dsm-skala", type=float, default=None)
    a = ap.parse_args()
    data, proj = Path(a.data), Path(a.work) / "proj.seamline"
    cmds = {
        "baru": ["baru", str(proj), "bench", "--crs", "32748"],
        "impor": ["impor", str(proj), str(data), "--cepat"],
        "fitur": ["fitur", str(proj)],
        "sfm": ["sfm", str(proj)],
        "georef": ["georef", str(proj)],
        "dsm": ["dsm", str(proj)] + (["--skala", str(a.dsm_skala)] if a.dsm_skala else []),
        "orto": ["orto", str(proj)],
        "ekspor": ["ekspor", str(proj)],
    }
    if "baru" in a.tahap.split(",") and proj.exists():
        import shutil
        shutil.rmtree(proj)
    res = []
    n = len(list(data.glob("*.JPG")))
    print(f"{n} foto")
    for st in a.tahap.split(","):
        r = run_stage(cmds[st])
        res.append(r)
        print(f"{st:7s} {r['sec']:8.1f} s  {r['rss_mb']:6d} MB  rc={r['rc']}")
        if r["rc"]:
            print(r["out"][-800:], r["err"])
            break
    summary = {"n_foto": n, "tahap": [{k: v for k, v in r.items() if k not in ("out", "err")} for r in res],
               "total_sec": round(sum(r["sec"] for r in res), 1)}
    if (proj / "work" / "dsm.npz").exists() and (data / "truth.npz").exists():
        summary["dsm_vs_truth"] = dsm_error(proj, data / "truth.npz")
        print("DSM vs kebenaran dasar:", summary["dsm_vs_truth"])
    if (proj / "work" / "sfm.npz").exists():
        z = np.load(proj / "work" / "sfm.npz")
        summary["sfm"] = {"terdaftar": int(len(z["ids"])), "titik": int(len(z["points"])), "rms_px": round(float(z["rms"]), 3)}
        print("SfM:", summary["sfm"])
    print(f"Total {summary['total_sec']} s")
    if a.json:
        Path(a.json).write_text(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
