from fastapi import APIRouter
from app.api.v1.endpoints import customers, leads

from app.api.v1.endpoints import customers

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(customers.router)
api_router.include_router(leads.router)