from fastapi import APIRouter

from app.api.v1.endpoints import (
    alerts,
    containers,
    environments,
    health,
    incidents,
    monitoring,
    nodes,
    services,
    webhooks,
)

api_router = APIRouter()

api_router.include_router(
    environments.router,
    prefix="/environments",
    tags=["Environments"],
)
api_router.include_router(nodes.router)
api_router.include_router(health.router)
api_router.include_router(monitoring.router)
api_router.include_router(containers.router)
api_router.include_router(services.router)
api_router.include_router(alerts.router)
api_router.include_router(incidents.router)
api_router.include_router(webhooks.router)

# ------------------------------------------------------------------------------
# API v1 Router Registration
# Endpoints will be mounted here in future phases (metrics, hosts, alerts)
# ------------------------------------------------------------------------------


@api_router.get("/status", tags=["System"])
async def get_system_status():
    """
    Get API v1 operational status.
    """
    return {
        "status": "operational",
        "version": "v1",
        "message": "InfraWatch API v1 root endpoint active.",
    }
