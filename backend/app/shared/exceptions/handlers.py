from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.shared.exceptions.base import AppException

_SENSITIVE_VALIDATION_PATHS = (
    "/device-templates",
    "/template-versions",
    "/template-sensors",
    "/template-preview",
    "/template-assignment",
    "/template-history",
)


def register_exception_handlers(app: FastAPI):

    @app.exception_handler(AppException)
    async def app_exception_handler(
        request: Request,
        exc: AppException,
    ):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "success": False,
                "message": exc.message,
                "data": None,
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request,
        exc: RequestValidationError,
    ):
        path = request.url.path or ""
        is_template_route = any(marker in path for marker in _SENSITIVE_VALIDATION_PATHS)
        sanitized_errors = []
        for err in exc.errors():
            cleaned = {
                "type": err.get("type"),
                "loc": err.get("loc"),
                "msg": err.get("msg"),
            }
            if not is_template_route and "input" in err:
                cleaned["input"] = err["input"]
            sanitized_errors.append(cleaned)
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": sanitized_errors},
        )
