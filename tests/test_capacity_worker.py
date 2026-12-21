import asyncio
import pytest
from src.ai_intelligence import capacity_worker


def test_timeout_terminates_worker(monkeypatch):
    class Pipe:
        closed = False
        def poll(self): return False
        def close(self): self.closed = True
    class Process:
        pid = 1
        alive = True
        terminated = False
        def start(self): pass
        def is_alive(self): return self.alive
        def terminate(self): self.alive = False; self.terminated = True
        def join(self, timeout): pass
    parent, child, process = Pipe(), Pipe(), Process()
    class Context:
        def Pipe(self, duplex): return parent, child
        def Process(self, **kwargs): return process
    monkeypatch.setattr(capacity_worker.multiprocessing, "get_context", lambda _: Context())
    with pytest.raises(TimeoutError):
        asyncio.run(capacity_worker.run_capacity_search("city", "project", "06", "port", timeout=0))
    assert process.terminated and parent.closed and child.closed
