"""The session said to root for the scripts of the site (otr/scripts.py): the event alone, root reads which script."""

from .. import client, conf


async def script_event(operation: str, **fields: str) -> None:
    """A session opened or over, when the settings have a script for one of the two. otrd starts the script in a unit of
    its own: nothing here waits for it."""
    settings = conf.Layers.now()
    if settings.get("SCRIPT_SESSION") or settings.get("SCRIPT_END"):
        await client.request(operation, **fields)
