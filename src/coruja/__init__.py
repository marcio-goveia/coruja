"""Coruja: desktop app to view and control TP-Link Tapo C200 cameras."""

import os

# NumPy's linear algebra library keeps one busy-waiting thread per core by default. The
# crying detector's matrices are small: one thread is as fast and uses a tenth of the CPU.
# It is read when NumPy is first imported, so it has to be set here.
for _name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_name, "1")

__version__ = "2.3.0"
APP_ID = "io.github.marcio_goveia.Coruja"
APP_NAME = "Coruja"
APP_SLUG = "coruja"  # folder and executable name
