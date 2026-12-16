from fastapi import APIRouter

from app.api.v1.endpoints import customers, followups, leads, tasks, team

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(customers.router)
api_router.include_router(leads.router)
api_router.include_router(followups.router)
api_router.include_router(tasks.router)
api_router.include_router(team.router)
