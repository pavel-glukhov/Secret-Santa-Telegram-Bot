from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.health import instance_lock, services_ok

router = APIRouter()


@router.get("/health")
async def health() -> JSONResponse:
    """200 while PostgreSQL and Redis answer and this instance holds the lock, else 503."""
    if instance_lock.held and await services_ok():
        return JSONResponse({"status": "ok"})
    return JSONResponse({"status": "unavailable"}, status_code=503)
