"""Зависимости FastAPI."""

from fastapi import Request

from sbornik.api.container import Container


def get_container(request: Request) -> Container:
    return request.app.state.container
