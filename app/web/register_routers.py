from fastapi import FastAPI

from app.web.routers import admin, admin_manage, health, webhooks


def register_fastapi_routers(app: FastAPI) -> None:
    app.include_router(health.router)
    app.include_router(webhooks.router)
    app.include_router(admin.router)
    app.include_router(admin_manage.router)
