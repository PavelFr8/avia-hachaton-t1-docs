"""Точка входа FastAPI: uvicorn sbornik.api.main:app."""

import logging

from fastapi import FastAPI

from sbornik.api.container import build_container, Container
from sbornik.api.routers import (
    admin,
    analyses,
    documents,
    health,
    help as help_router,
    requirement_groups,
)
from sbornik.domain.models import CONTRACT_VERSION
from sbornik.settings import AppSettings


def create_app(container: Container | None = None) -> FastAPI:
    logging.basicConfig(level=logging.INFO)
    app = FastAPI(
        title="Сборщик правок",
        version=CONTRACT_VERSION,
        description="Поиск противоречий в авиационных документах",
    )
    app.state.container = container or build_container(AppSettings())
    for router in (
        health.router,
        documents.router,
        analyses.router,
        requirement_groups.router,
        admin.router,
        help_router.router,
    ):
        app.include_router(router, prefix="/api")
    return app


app = create_app()
