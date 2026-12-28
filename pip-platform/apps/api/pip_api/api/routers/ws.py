"""WebSocket: live extraction progress and region highlighting.

The client connects to /ws/documents/{id}?token=<jwt> and receives the region
state transitions the agents publish. Two details that matter:

  * On connect we replay current state before streaming. Without that, a client
    that opens the workspace mid-extraction sees an empty page until the next
    event fires, which looks like a hang.
  * The token is a query param because browsers cannot set headers on a
    WebSocket handshake. It is still a real JWT and is verified before the
    socket is accepted -- and tenancy is checked, so you cannot subscribe to
    another org's document by guessing an id.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import selectinload

from ...adapters.events import bus, page_event, region_event
from ...core.security import decode_access_token
from ...db.base import SessionLocal
from ...db.models import Document, Page, User

log = logging.getLogger("pip.ws")
router = APIRouter()


@router.websocket("/ws/documents/{document_id}")
async def document_stream(websocket: WebSocket, document_id: str, token: str = Query(...)):
    payload = decode_access_token(token)
    if not payload:
        await websocket.close(code=4401, reason="Invalid or expired token")
        return

    try:
        doc_uuid = uuid.UUID(document_id)
    except ValueError:
        await websocket.close(code=4400, reason="Malformed document id")
        return

    db = SessionLocal()
    try:
        doc = (
            db.query(Document)
            .options(selectinload(Document.pages).selectinload(Page.regions))
            .filter(Document.id == doc_uuid)
            .one_or_none()
        )
        # M5: re-check the user like get_principal does -- a deactivated user (or one moved to
        # another org) must not keep streaming on a still-valid token; tenancy comes from the DB.
        try:
            user = db.query(User).filter(User.id == uuid.UUID(str(payload.get("sub")))).one_or_none()
        except (ValueError, TypeError):
            user = None
        if user is None or not user.is_active:
            await websocket.close(code=4401, reason="User not found or deactivated")
            return
        if doc is None or doc.org_id != user.org_id:
            await websocket.close(code=4404, reason="Document not found")
            return

        await websocket.accept()

        # --- replay: bring a late joiner fully up to date, then stream ---
        await websocket.send_json({
            "type": "snapshot.begin",
            "document_id": document_id,
            "status": doc.status.value,
            "coverage": doc.coverage_pct,
            "page_count": doc.page_count,
        })
        for page in doc.pages:
            await websocket.send_json(page_event(page, "snapshot"))
            for r in page.regions:
                await websocket.send_json(region_event(r, page.page_number, "snapshot"))
        await websocket.send_json({"type": "snapshot.end", "document_id": document_id})
    finally:
        db.close()

    async def pump():
        async for event in bus().subscribe(document_id):
            await websocket.send_json(event)

    task = asyncio.create_task(pump())
    try:
        # Read loop exists purely to notice the client going away; the browser
        # sends nothing. Without it, a closed tab would leak the pump task.
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception as e:
        log.debug("ws closed for %s: %s", document_id, e)
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
