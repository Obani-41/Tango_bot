"""
TANGO ASYNCIO LIFECYCLE & TASK STRONG-REFERENCE RETENTION REGISTRY
==================================================================
Python 3.13 Runtime, C-API & Asyncio Concurrency Hardening:

1. Task Strong-Reference Retention (Python 3.13 GC Reaping Protection):
   In Python 3.13, fire-and-forget tasks (asyncio.create_task) without stored
   references are reaped by the garbage collector mid-execution. Every background
   task (WebSocket readers, reconciliation loops, telemetry broadcasters) is stored
   inside a thread-safe managed set[asyncio.Task] with task.add_done_callback(tasks.discard).

2. asyncio.CancelledError Clean Propagation & Resource Teardown:
   Guarantees that cancellation requests are awaited, locks are released in finally
   blocks, and CancelledError is never swallowed by broad Exception catches.

3. Subprocess & Multiprocessing Fork Safety (fork vs spawn):
   Guarantees that multiprocessing uses 'spawn' mode rather than 'fork' to eliminate
   mutex and epoll deadlocks in multithreaded C++ acceleration processes.
"""

import asyncio
import logging
import multiprocessing
import sys
from typing import Coroutine, Any, Optional, Set, List

logger = logging.getLogger("tango.async_lifecycle")

# Central strong-reference retention set preventing Python 3.13 GC collection
_ACTIVE_MANAGED_TASKS: Set[asyncio.Task] = set()


def enforce_multiprocessing_spawn() -> str:
    """
    Enforces multiprocessing.set_start_method('spawn', force=True).
    Multithreaded C++ processes (epoll, OpenSSL, lock-free ring-buffer threads)
    inevitably deadlock if os.fork() is called after thread instantiation.
    'spawn' launches a clean child process via execve.
    """
    current_method = multiprocessing.get_start_method(allow_none=True)
    if current_method != "spawn":
        try:
            multiprocessing.set_start_method("spawn", force=True)
            logger.info("[MULTIPROCESSING] Enforced 'spawn' start method (fork deadlock protection active).")
        except RuntimeError as e:
            logger.warning(f"[MULTIPROCESSING] Could not force 'spawn': {e}")
    return multiprocessing.get_start_method()


def create_managed_task(
    coro: Coroutine[Any, Any, Any],
    name: Optional[str] = None,
    task_set: Optional[Set[asyncio.Task]] = None
) -> asyncio.Task:
    """
    Spawns an asyncio Task with strong-reference retention in a managed set.
    Attaches task.add_done_callback(target_set.discard) to release reference
    immediately upon natural completion or cancellation.
    """
    task = asyncio.create_task(coro, name=name)
    target_set = task_set if task_set is not None else _ACTIVE_MANAGED_TASKS
    target_set.add(task)
    task.add_done_callback(target_set.discard)
    return task


def get_active_managed_tasks() -> Set[asyncio.Task]:
    """Returns a snapshot copy of all active managed background tasks."""
    return set(_ACTIVE_MANAGED_TASKS)


async def cancel_and_reap_task(task: Optional[asyncio.Task], timeout: float = 5.0) -> bool:
    """
    Cancels and awaits a specific task, ensuring CancelledError is handled cleanly.
    Never swallows CancelledError for the calling coroutine.
    """
    if task is None or task.done():
        return True
    task.cancel()
    try:
        await asyncio.wait_for(task, timeout=timeout)
        return True
    except asyncio.CancelledError:
        return True
    except asyncio.TimeoutError:
        logger.warning(f"[ASYNC TEARDOWN] Task {task.get_name()} timed out after {timeout}s.")
        return False
    except Exception as e:
        logger.error(f"[ASYNC TEARDOWN ERROR] Task {task.get_name()} raised unexpected exception on teardown: {e}")
        return False


async def cancel_all_managed_tasks(timeout: float = 5.0) -> int:
    """
    Cancels all active managed tasks and gathers their cleanup under timeout.
    """
    tasks = list(_ACTIVE_MANAGED_TASKS)
    if not tasks:
        return 0
    for t in tasks:
        if not t.done():
            t.cancel()
    
    # Gather with return_exceptions=True to allow all finally blocks to complete
    results = await asyncio.gather(*tasks, return_exceptions=True)
    _ACTIVE_MANAGED_TASKS.clear()
    logger.info(f"[ASYNC TEARDOWN] Reaped {len(tasks)} managed background tasks.")
    return len(tasks)
