import uuid
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_swagger_ui_html, get_swagger_ui_oauth2_redirect_html
from fastapi.staticfiles import StaticFiles
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import logger
from app.api.v1.router import api_router
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from app.schemas.incident import IncidentListQuery


class InfraWatchAPI(FastAPI):
    def openapi(self) -> dict:
        document = super().openapi()
        schemas = document["components"]["schemas"]
        # FastAPI flattens Query models into parameters. Also show the model under Schemas.
        if "IncidentListQuery" not in schemas:
            schemas["IncidentListQuery"] = IncidentListQuery.model_json_schema()
        return document


def create_application() -> FastAPI:
    """
    Application factory for InfraWatch FastAPI Service.
    """
    application = InfraWatchAPI(
        title=settings.PROJECT_NAME,
        version=settings.VERSION,
        openapi_url=f"{settings.API_V1_STR}/openapi.json",
        docs_url=None,
        redoc_url="/redoc",
    )

    # Serve Swagger UI locally so the monitoring lab does not depend on a CDN.
    application.mount("/docs/assets", StaticFiles(packages=[("fastapi_offline", "static")]))

    @application.get("/docs", include_in_schema=False)
    async def swagger_ui(request: Request):
        root = request.scope.get("root_path", "").rstrip("/")
        return get_swagger_ui_html(
            openapi_url=f"{root}{application.openapi_url}",
            title=f"{application.title} - Swagger UI",
            swagger_js_url=f"{root}/docs/assets/swagger-ui-bundle.js",
            swagger_css_url=f"{root}/docs/assets/swagger-ui.css",
            swagger_favicon_url=f"{root}/docs/assets/favicon.png",
            oauth2_redirect_url=f"{root}{application.swagger_ui_oauth2_redirect_url}",
        )

    @application.get(application.swagger_ui_oauth2_redirect_url, include_in_schema=False)
    async def swagger_ui_redirect():
        return get_swagger_ui_oauth2_redirect_html()

    # Set up CORS middleware
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.BACKEND_CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Mount API v1 router
    application.include_router(api_router, prefix=settings.API_V1_STR)
    application.middleware("http")(request_id_middleware)
    register_exception_handlers(application)

    return application


async def request_id_middleware(request: Request, call_next):
    # Kế thừa X-Request-ID từ client nếu là UUID hợp lệ, ngược lại tự sinh UUID mới (Mục 2.1)
    incoming_id = request.headers.get("X-Request-ID")
    try:
        req_id = str(uuid.UUID(incoming_id)) if incoming_id else str(uuid.uuid4())
    except ValueError:
        req_id = str(uuid.uuid4())

    # Lưu vào request.state để các endpoint và exception handler sử dụng
    request.state.request_id = req_id

    response = await call_next(request)

    # Gắn X-Request-ID vào Response Header (Mục 2.1)
    response.headers["X-Request-ID"] = req_id
    return response


app = create_application()


@app.on_event("startup")
async def startup_event():
    logger.info("Starting up InfraWatch Backend Service...")
    logger.info(f"Target Prometheus URL configured at: {settings.PROMETHEUS_URL}")


@app.on_event("shutdown")
async def shutdown_event():
    logger.info("Shutting down InfraWatch Backend Service...")


@app.get("/health", tags=["Health"])
async def health_check():
    """
    Standard health check endpoint for container orchestrators and load balancers.
    """
    return {
        "status": "healthy",
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT
    }


@app.get("/", tags=["Root"])
async def root():
    """
    Root endpoint directing to API documentation.
    """
    return {
        "message": f"Welcome to {settings.PROJECT_NAME}",
        "docs": "/docs",
        "health": "/health",
        "api_v1": settings.API_V1_STR
    }


@app.exception_handler(HTTPException)
async def custom_http_exception_handler(request: Request, exc: HTTPException):
    req_id = getattr(request.state, "request_id", "unknown")
    if isinstance(exc.detail, dict) and "code" in exc.detail:
        error_body = {
            "code": exc.detail["code"],
            "message": exc.detail.get("message", "Lỗi xử lý yêu cầu."),
            "details": exc.detail.get("details"),
            "request_id": req_id,
        }
    else:
        error_body = {
            "code": "HTTP_ERROR",
            "message": str(exc.detail),
            "request_id": req_id,
        }
    return JSONResponse(status_code=exc.status_code, content={"error": error_body})
