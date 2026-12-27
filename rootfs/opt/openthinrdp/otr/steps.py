"""Work made of steps that do not need each other."""

from collections.abc import Callable, Iterable

from . import events


def each(what: str, steps: Iterable[Callable[..., object]], *given: object) -> list[Callable[..., object]]:
    """Every step runs with what is GIVEN; one that fails is said and stops no other, the network above all. Those that
    failed."""
    failed = []
    for step in steps:
        try:
            step(*given)
        except Exception as why:  # noqa: BLE001 - one step that fails stops no other, the network above all
            events.event(f"{what}: {step.__name__} failed: {why}")
            failed.append(step)
    return failed
