"""API v1 总路由汇总。"""

from fastapi import APIRouter

from app.api.v1.actions import router as actions_router
from app.api.v1.ai_probe import router as ai_probe_router
from app.api.v1.assets import router as assets_router
from app.api.v1.audits import router as audits_router
from app.api.v1.calibration import router as calibration_router
from app.api.v1.content_studio import router as content_studio_router
from app.api.v1.facts import router as facts_router
from app.api.v1.health import router as health_router
from app.api.v1.intel_v4 import router as intel_v4_router
from app.api.v1.judges import router as judges_router
from app.api.v1.maintenance import router as maintenance_router
from app.api.v1.metrics import router as metrics_router
from app.api.v1.questions import router as questions_router
from app.api.v1.runs import router as runs_router
from app.api.v1.self_check import router as self_check_router
from app.api.v1.signals import router as signals_router
from app.api.v1.system_admin import router as system_admin_router
from app.api.v1.workspaces import router as workspaces_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router)
api_v1_router.include_router(workspaces_router)
api_v1_router.include_router(facts_router)
api_v1_router.include_router(audits_router)
api_v1_router.include_router(questions_router)
api_v1_router.include_router(runs_router)
api_v1_router.include_router(calibration_router)
api_v1_router.include_router(judges_router)
api_v1_router.include_router(maintenance_router)
api_v1_router.include_router(metrics_router)
api_v1_router.include_router(signals_router)
api_v1_router.include_router(assets_router)
api_v1_router.include_router(content_studio_router)
api_v1_router.include_router(actions_router)
api_v1_router.include_router(ai_probe_router)
api_v1_router.include_router(self_check_router)
api_v1_router.include_router(system_admin_router)
api_v1_router.include_router(intel_v4_router)
