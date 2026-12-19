from fastapi import APIRouter

from app.api.v1 import (
    activity,
    ai,
    applications,
    auth,
    businesses,
    clients,
    communication,
    connections,
    dashboard,
    health,
    memory,
    notifications,
    platform,
    portal,
    projects,
    reports,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(applications.router)
api_router.include_router(connections.router)
api_router.include_router(businesses.router)
api_router.include_router(clients.router)
api_router.include_router(dashboard.router)
api_router.include_router(projects.router)
api_router.include_router(communication.router)
api_router.include_router(notifications.router)
api_router.include_router(reports.router)
api_router.include_router(ai.router)
api_router.include_router(portal.router)
api_router.include_router(memory.router)
api_router.include_router(activity.router)
api_router.include_router(platform.router)
