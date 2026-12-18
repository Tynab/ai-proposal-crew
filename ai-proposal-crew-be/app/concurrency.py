import asyncio
from weakref import WeakKeyDictionary

_semaphores: "WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, asyncio.Semaphore]]" = WeakKeyDictionary()


def loop_semaphore(name: str, size: int) -> asyncio.Semaphore:
    """A named semaphore for the running event loop (a semaphore cannot be shared across loops)."""
    loop = asyncio.get_running_loop()
    per_loop = _semaphores.setdefault(loop, {})
    semaphore = per_loop.get(name)
    if semaphore is None:
        semaphore = per_loop[name] = asyncio.Semaphore(size)
    return semaphore
