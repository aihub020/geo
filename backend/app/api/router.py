"""API v1 总路由汇总。"""

from fastapi import APIRouter

from app.api.v1.audits import router as audits_router
from app.api.v1.facts import router as facts_router
from app.api.v1.health import router as health_router
from app.api.v1.workspaces import router as workspaces_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router)
api_v1_router.include_router(workspaces_router)
api_v1_router.include_router(facts_router)
api_v1_router.include_router(audits_router)
