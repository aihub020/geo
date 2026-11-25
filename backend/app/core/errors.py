"""统一错误码与 REST API 响应结构定义。

严格遵循 docs/SPEC.md 5.4 节契约：{ "code": 0, "message": "ok", "data": ... }。
"""

from enum import IntEnum
from typing import Any, Generic, TypeVar

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

T = TypeVar("T")


class ErrorCode(IntEnum):
    """全局业务错误码枚举（禁止在路由中散落魔法数字）。"""

    OK = 0
    VALIDATION_ERROR = 1001
    CONFIG_ERROR = 1002
    RESOURCE_NOT_FOUND = 1003
    BUDGET_EXCEEDED = 2001
    COMPLIANCE_BLOCKED = 2002
    IMMUTABLE_RECORD_VIOLATION = 2003
    JUDGE_INVERSION_BLOCKED = 2004
    INTERNAL_ERROR = 5000


class ApiResponse(BaseModel, Generic[T]):
    """统一 REST 响应信封。"""

    code: int = int(ErrorCode.OK)
    message: str = "ok"
    data: T | None = None


class AppError(Exception):
    """可控业务异常基类。"""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        http_status: int = status.HTTP_400_BAD_REQUEST,
        data: Any = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.data = data


def register_exception_handlers(app: FastAPI) -> None:
    """为 FastAPI 实例挂载全局统一异常处理器。"""

    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        payload = ApiResponse(code=int(exc.code), message=exc.message, data=exc.data)
        return JSONResponse(status_code=exc.http_status, content=payload.model_dump())

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _: Request, exc: RequestValidationError
    ) -> JSONResponse:
        payload = ApiResponse(
            code=int(ErrorCode.VALIDATION_ERROR),
            message="请求参数校验未通过",
            data={"errors": exc.errors()},
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=payload.model_dump(),
        )
