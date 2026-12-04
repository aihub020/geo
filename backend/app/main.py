"""FastAPI 应用单一入口（启动时强制校验全部配置与行业包）。"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse

from app.api.router import api_v1_router
from app.core.config import get_config_bundle
from app.core.errors import register_exception_handlers
from app.core.runtime_log import configure_logging

_SWAGGER_JS_CDN = "https://cdn.bootcdn.net/ajax/libs/swagger-ui/5.17.14/swagger-ui-bundle.min.js"
_SWAGGER_CSS_CDN = "https://cdn.bootcdn.net/ajax/libs/swagger-ui/5.17.14/swagger-ui.min.css"


def create_app() -> FastAPI:
    """构建并初始化 FastAPI 实例；若配置校验失败则在启动阶段立即报错退出。"""
    bundle = get_config_bundle()
    # 先把标准库日志接到 data/logs/app.log，避免出问题只能翻控制台
    configure_logging()

    application = FastAPI(
        title=bundle.settings.app.name,
        version=bundle.settings.app.version,
        docs_url=None,
        redoc_url="/redoc",
    )

    @application.get("/docs", include_in_schema=False)
    async def custom_swagger_ui_html() -> HTMLResponse:
        """使用国内稳定 CDN 加载 Swagger UI，解决海外 jsdelivr 不可达导致的白屏问题。"""
        return get_swagger_ui_html(
            openapi_url=application.openapi_url or "/openapi.json",
            title=f"{application.title} - 接口文档",
            swagger_js_url=_SWAGGER_JS_CDN,
            swagger_css_url=_SWAGGER_CSS_CDN,
        )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=bundle.env.cors_origins,
        allow_origin_regex=r"^(chrome-extension|extension|moz-extension)://.*$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(application)
    application.include_router(api_v1_router, prefix=bundle.settings.app.api_prefix)
    return application


app = create_app()
