import multiprocessing
try:
    multiprocessing.set_start_method("spawn", force=True)
except (RuntimeError, ValueError):
    pass

"""
Tango Sovereign Quantitative Execution Platform — Root Entrypoint.
Enforces multiprocessing 'spawn' start method to prevent C++ thread fork deadlocks.
"""

import sys
import os

root_dir = os.path.dirname(os.path.abspath(__file__))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from tango.main import run_server

if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8000"))
    run_server(host=host, port=port)
