# Seamline

Aplikasi desktop **offline** untuk mengolah foto udara (drone DJI/Autel hobi) menjadi **ortofoto** dan **DSM**, untuk staf GIS di site dengan area kecil (≤ 100 ha). Tujuannya menggantikan alur Agisoft Metashape + logbook Excel dengan satu aplikasi yang mesin fotogrametrinya dibuat sendiri.

> Status: **tahap 1** (baca foto, EXIF, QC) sudah jalan. Tahap berikutnya ada di [docs/roadmap.md](docs/roadmap.md).

## Pakai (tahap 1)

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
seamline qc /path/ke/folder_foto --xlsx hasil_qc.xlsx
pytest
```

QC mengecek: foto blur, terlalu gelap/terang, tanpa GPS, posisi duplikat, serta memperkirakan GSD dan overlap dari EXIF/XMP.

## Dokumen

- [docs/konsep.md](docs/konsep.md): masalah, pengguna, alur kerja, prinsip desain
- [docs/arsitektur.md](docs/arsitektur.md): modul, stack, format data proyek
- [docs/roadmap.md](docs/roadmap.md): tahap 1–7 dan cara mengukur hasil
