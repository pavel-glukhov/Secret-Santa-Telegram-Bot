from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.health import health_report

router = APIRouter()


@router.get("/health")
async def health() -> JSONResponse:
    """200 while PostgreSQL and Redis answer and this instance holds the lock, else 503 with the reason."""
    healthy, report = await health_report()
    return JSONResponse(report, status_code=200 if healthy else 503)
