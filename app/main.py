"""Punto de entrada FastAPI de AgroClima Decide."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.lots import router as lots_router
from app.api.map import router as map_router
from app.api.zones import router as zones_router
from app.db import init_db
from app.settings import get_settings


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Inicializa recursos al arrancar la aplicación."""
    init_db()
    if get_settings().prewarm:
        from scripts.prewarm import run_prewarm

        await run_prewarm()
    yield


app = FastAPI(
    title="AgroClima Decide API",
    version="0.1.0",
    description="Apoyo a la decisión agroclimática para centros de acopio y productores en Santa Cruz.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(zones_router)
app.include_router(lots_router)
app.include_router(map_router)
