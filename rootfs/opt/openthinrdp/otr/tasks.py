"""Waiting for one of several things, and what nobody waits for."""

import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar

T = TypeVar("T")

_ALONE: set["asyncio.Task[Any]"] = set()  # asyncio itself keeps only a weak reference to a task


async def first(*waits: Coroutine[Any, Any, T]) -> T:
    """What the first one that ends says; the others are stopped, and are over when this returns."""
    tasks = [asyncio.ensure_future(wait) for wait in waits]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        return next(task for task in tasks if task in done).result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def never() -> None:
    """For a wait that only others end."""
    await asyncio.Event().wait()


def alone(work: Coroutine[Any, Any, Any]) -> None:
    """WORK goes on by itself, kept until it ends."""
    task = asyncio.ensure_future(work)
    _ALONE.add(task)
    task.add_done_callback(_ALONE.discard)
