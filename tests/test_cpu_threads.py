"""NumPy must not start one busy thread per core."""

import os
import subprocess
import sys


def test_importing_the_app_limits_numpy_threads():
    env = {k: v for k, v in os.environ.items() if not k.endswith("_THREADS")}
    code = "import coruja.yamnet, os; print(os.environ['OPENBLAS_NUM_THREADS'])"
    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "1"
