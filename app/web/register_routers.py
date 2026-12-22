from fastapi import FastAPI

from app.web.routers import admin, health, webhooks


def register_fastapi_routers(app: FastAPI) -> None:
    app.include_router(health.router)
    app.include_router(webhooks.router)
    app.include_router(admin.router)
