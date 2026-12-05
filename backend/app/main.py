import uuid
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.core.logging import logger
from app.api.v1.router import api_router
from app.db.base import Base
from app.db.session import engine
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse



Base.metadata.create_all(bind=engine)

def create_application() -> FastAPI:
    """
    Application factory for InfraWatch FastAPI Service.
    """
    application = FastAPI(
        title=settings.PROJECT_NAME,
        version=settings.VERSION,
        openapi_url=f"{settings.API_V1_STR}/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
    )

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

    return application


app = create_application()

@app.middleware("http")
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


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    req_id = getattr(request.state, "request_id", "unknown")
    details = [
        {"field": ".".join(str(loc) for loc in err["loc"]), "issue": err["msg"]}
        for err in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Tham số đầu vào không hợp lệ.",
                "details": details,
                "request_id": req_id,
            }
        },
    )