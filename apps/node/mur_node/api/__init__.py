"""Routers REST del nodo MUR."""

from fastapi import APIRouter

from mur_node.api import (
    cognition,
    cooperation,
    identity,
    memory,
    messaging,
    providers,
    social,
    system,
)


def build_routers() -> list[APIRouter]:
    return [
        system.router,
        identity.router,
        social.router,
        messaging.router,
        cognition.router,
        cooperation.router,
        memory.router,
        providers.router,
    ]


__all__ = ["build_routers"]