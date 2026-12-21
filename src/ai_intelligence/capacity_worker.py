"""Capacity research isolated in a process that can be stopped on timeout."""
import asyncio
import multiprocessing

_active_searches = set()


def _worker(pipe, args):
    try:
        from src.ai_intelligence.capacity_expansion import discover_capacity
        result = discover_capacity(*args)
        if result.get("record") is not None:
            result["record"] = result["record"].model_dump()
        pipe.send((True, result))
    except Exception as exc:
        pipe.send((False, str(exc)))
    finally:
        pipe.close()


async def run_capacity_search(*args, timeout=180):
    key = tuple(args)
    if key in _active_searches:
        raise RuntimeError("Capacity search already running for this project and facility")
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe(duplex=False)
    process = ctx.Process(target=_worker, args=(child, args))
    _active_searches.add(key)
    try:
        process.start()
        child.close()
        deadline = asyncio.get_running_loop().time() + timeout
        while not parent.poll():
            if not process.is_alive():
                raise RuntimeError("Capacity worker exited without a result")
            if asyncio.get_running_loop().time() >= deadline:
                raise TimeoutError("Capacity search timed out")
            await asyncio.sleep(.1)
        ok, result = parent.recv()
        if not ok:
            raise RuntimeError(result)
        return result
    finally:
        if process.is_alive():
            process.terminate()
        if process.pid is not None:
            process.join(timeout=2)
            if process.is_alive():
                process.kill()
                process.join(timeout=2)
        parent.close()
        child.close()
        _active_searches.discard(key)
