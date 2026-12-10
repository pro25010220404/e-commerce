import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .context import get_request_id

logger = logging.getLogger(__name__)

STATUS_CODES = {
    400: 40001,
    401: 20001,
    403: 20002,
    404: 30001,
    405: 10004,
}


class AppError(Exception):
    """业务/权限异常：携带业务码、用户可读消息与 HTTP 状态码。"""

    def __init__(self, code: int, message: str, status_code: int = 400, detail: Any | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.detail = message if detail is None else detail


def _payload(code: int, message: str, detail: Any) -> dict[str, Any]:
    return {
        "code": code,
        "message": message,
        "request_id": get_request_id(),
        "detail": detail,
    }


def error_response(code: int, message: str, status_code: int, detail: Any | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=_payload(code, message, message if detail is None else detail),
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError):
        return error_response(exc.code, exc.message, exc.status_code, exc.detail)

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(request: Request, exc: StarletteHTTPException):
        code = STATUS_CODES.get(exc.status_code, 90001 if exc.status_code >= 500 else 40001)
        message = str(exc.detail)
        return error_response(code, message, exc.status_code, exc.detail)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError):
        return error_response(10001, "参数校验失败", 422, jsonable_encoder(exc.errors()))

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception):
        logger.exception("未处理异常, path=%s", request.url.path)
        return error_response(90001, "系统异常", 500, "系统异常")
