"""Seamline: pengolahan foto udara offline untuk staf GIS di site."""
__version__ = "0.1.0"

# Matching memakai pool thread sendiri; BLAS multi-thread di dalamnya malah memperlambat (oversubscription).
# Harus diatur sebelum NumPy diimpor, jadi di sini; setdefault supaya pengguna tetap bisa menimpa.
import os as _os

for _v in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    _os.environ.setdefault(_v, "1")
