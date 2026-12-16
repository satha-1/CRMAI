"""Pushes small events to open WebSockets: the staff inbox and the website chat widget (CRM-49).

Events only say what changed ({"type": "message.created", "conversation_id": ...}); clients refetch through the
normal API, so every permission check stays where it is. Clients also keep polling, so a lost event costs a few
seconds, never data.
"""

import asyncio
import contextlib
import threading
import uuid
from collections import defaultdict

from fastapi import WebSocket

# shortcut: sockets live in this process's memory, so this works with one uvicorn worker (as configured);
# with several workers or replicas, fan events out through RabbitMQ (ADR-013) instead.
_lock = threading.Lock()
_staff: dict[tuple[uuid.UUID, uuid.UUID], set[WebSocket]] = defaultdict(set)  # (organization, user)
_visitors: dict[uuid.UUID, set[WebSocket]] = defaultdict(set)  # conversation
_loop: asyncio.AbstractEventLoop | None = None


@contextlib.contextmanager
def _registered(table: dict, key, socket: WebSocket):
    global _loop
    _loop = asyncio.get_running_loop()
    with _lock:
        table[key].add(socket)
    try:
        yield
    finally:
        with _lock:
            table[key].discard(socket)
            if not table[key]:
                del table[key]


def staff_socket(organization_id: uuid.UUID, user_id: uuid.UUID, socket: WebSocket):
    return _registered(_staff, (organization_id, user_id), socket)


def visitor_socket(conversation_id: uuid.UUID, socket: WebSocket):
    return _registered(_visitors, conversation_id, socket)


def message_created(organization_id: uuid.UUID, conversation_id: uuid.UUID) -> None:
    """Call after the commit. Safe from the worker threads that run the sync endpoints."""
    with _lock:
        sockets = [s for (org, _), group in _staff.items() if org == organization_id for s in group]
        sockets += list(_visitors.get(conversation_id, ()))
    _send(sockets, {"type": "message.created", "conversation_id": str(conversation_id)})


def notification_created(organization_id: uuid.UUID, user_id: uuid.UUID) -> None:
    with _lock:
        sockets = list(_staff.get((organization_id, user_id), ()))
    _send(sockets, {"type": "notification.created"})


def _send(sockets: list[WebSocket], event: dict) -> None:
    if not sockets or _loop is None:
        return
    for socket in sockets:
        asyncio.run_coroutine_threadsafe(_send_one(socket, event), _loop)


async def _send_one(socket: WebSocket, event: dict) -> None:
    # A socket that closed in between is removed by its own handler; nothing to do here.
    with contextlib.suppress(Exception):
        await socket.send_json(event)
