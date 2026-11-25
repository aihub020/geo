"""FastAPI 应用单一入口（启动时强制校验全部配置与行业包）。"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_v1_router
from app.core.config import get_config_bundle
from app.core.errors import register_exception_handlers


def create_app() -> FastAPI:
    """构建并初始化 FastAPI 实例；若配置校验失败则在启动阶段立即报错退出。"""
    bundle = get_config_bundle()

    application = FastAPI(
        title=bundle.settings.app.name,
        version=bundle.settings.app.version,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=bundle.env.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(application)
    application.include_router(api_v1_router, prefix=bundle.settings.app.api_prefix)
    return application


app = create_app()
