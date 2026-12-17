from fastapi import APIRouter

from app.api.v1 import activity, auth, businesses, clients, dashboard, health, memory

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(businesses.router)
api_router.include_router(clients.router)
api_router.include_router(dashboard.router)
api_router.include_router(memory.router)
api_router.include_router(activity.router)
