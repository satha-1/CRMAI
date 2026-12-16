from fastapi import APIRouter

from app.api.v1.endpoints import conversations, live, meta_webhook, widget

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(conversations.router)
api_router.include_router(widget.router)
api_router.include_router(meta_webhook.router)
api_router.include_router(live.router)
