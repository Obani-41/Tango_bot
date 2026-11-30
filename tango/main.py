"""
Tango Institutional Scalping & HFT Quant Engine.
Main entrypoint for running the web server and trading engine.
Fully cross-platform compatible with Windows, Linux, and macOS.
"""

import sys
import os
import asyncio
import logging
from typing import Optional

# Ensure root workspace directory is in python path
root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

# Automated dependency check & self-healing
try:
    import uvicorn
    import fastapi
    import websockets
except ImportError:
    print("[TANGO BOOTSTRAP] Missing dependencies detected. Self-healing environment...")
    scripts_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
    ensure_script = os.path.join(scripts_dir, "ensure_dependencies.py")
    if os.path.exists(ensure_script):
        import subprocess
        subprocess.run([sys.executable, ensure_script], check=True)
    import uvicorn
    import fastapi
    import websockets

from tango.core.logging_system import configure_global_logging

hp_logger = configure_global_logging(root_level=logging.INFO)
logger = logging.getLogger("tango.main")


def run_server(host: Optional[str] = None, port: Optional[int] = None):
    host = host or os.getenv("TANGO_BIND_HOST", "127.0.0.1")
    port = int(port or os.getenv("TANGO_BIND_PORT", "8000"))
    is_windows = sys.platform == "win32"

    if is_windows:
        logger.info("[ENGINE SPEED] Windows platform detected: Configuring native Windows Proactor event loop.")
        try:
            asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
        except Exception as e:
            logger.info(f"[ENGINE SPEED] Windows event loop policy: {e}")
        loop_backend = "asyncio"
    else:
        try:
            import uvloop
            uvloop.install()
            logger.info("[ENGINE SPEED] Linux/macOS: uvloop C-event loop installed successfully.")
            loop_backend = "uvloop"
        except Exception as e:
            logger.info(f"[ENGINE SPEED] Running standard asyncio event loop: {e}")
            loop_backend = "auto"

    import gc
    # Ultra-Low Latency GC Optimization:
    # Scale generational thresholds to prevent multi-millisecond GC sweeps during high-frequency tick bursts
    gc.set_threshold(100000, 10, 10)
    logger.info("[ENGINE SPEED] Tuned Python GC generational thresholds (100k, 10, 10) for zero-jitter tick processing.")

    logger.info(f"Starting Tango HFT Quant Platform on http://{host}:{port} (loop={loop_backend}) ...")
    uvicorn.run("tango.api.app:app", host=host, port=port, log_level="info", reload=False, loop=loop_backend)


if __name__ == "__main__":
    bind_host = os.getenv("TANGO_BIND_HOST", "127.0.0.1")
    bind_port = 8000
    if len(sys.argv) > 1 and sys.argv[1].isdigit():
        bind_port = int(sys.argv[1])
    elif os.getenv("TANGO_BIND_PORT", "").isdigit():
        bind_port = int(os.getenv("TANGO_BIND_PORT", "8000"))
    run_server(host=bind_host, port=bind_port)
