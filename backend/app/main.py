from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.encoders import ENCODERS_BY_TYPE
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config.settings import settings

from app.database.connection import (
    connect_to_database,
    close_database_connection,
    get_database,
)

from app.routers import (
    auth_routes,
    website_routes,
    crawler_routes,
    seo_routes,
    ai_routes,
    fix_routes,
    report_routes,
    share_routes,
    subscription_routes,
    billing_routes,
    credit_routes,
    api_key_routes,
    admin_routes,
    wordpress_routes,
    insights_routes,
    admin_settings_routes,
    admin_insights_routes,
    admin_module_routes,
    admin_report_files_routes,
    admin_share_routes,
)
from app.analytics import scheduler as insights_scheduler
from app.services import payment_followup
from app.services.activity_log_service import log_system_event


def _encode_datetime(value: datetime) -> str:
    """The database returns UTC times without a timezone. Say so explicitly, or browsers
    read them as local time (5h30 off in India)."""
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()


ENCODERS_BY_TYPE[datetime] = _encode_datetime


@asynccontextmanager
async def lifespan(app: FastAPI):
    connect_to_database()
    insights_scheduler.start(get_database)
    payment_followup.start(get_database)
    yield
    insights_scheduler.stop()
    payment_followup.stop()
    close_database_connection()


app = FastAPI(
    title=settings.APP_NAME,
    description="AI Powered SEO Analysis and Automation API",
    version="2.0.0",
    lifespan=lifespan,
)


# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        settings.FRONTEND_ORIGIN,
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],  # report downloads keep their file name
)


@app.middleware("http")
async def api_error_logging_middleware(request: Request, call_next):
    try:
        response = await call_next(request)
        if response.status_code >= 500:
            log_system_event(
                "api_error",
                f"HTTP {response.status_code} on {request.method} {request.url.path}",
                severity="error",
                metadata={"method": request.method, "path": str(request.url.path), "status_code": response.status_code},
            )
        return response
    except Exception as exc:
        log_system_event(
            "api_error",
            f"Unhandled exception on {request.method} {request.url.path}: {exc}",
            severity="error",
            metadata={"method": request.method, "path": str(request.url.path)},
        )
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})


# Register existing API routers
app.include_router(auth_routes.router, prefix=settings.API_PREFIX)
app.include_router(website_routes.router, prefix=settings.API_PREFIX)
app.include_router(crawler_routes.router, prefix=settings.API_PREFIX)
app.include_router(seo_routes.router, prefix=settings.API_PREFIX)
app.include_router(ai_routes.router, prefix=settings.API_PREFIX)
app.include_router(fix_routes.router, prefix=settings.API_PREFIX)
app.include_router(report_routes.router, prefix=settings.API_PREFIX)
app.include_router(share_routes.router, prefix=settings.API_PREFIX)

# Register SaaS & WordPress API routers
app.include_router(subscription_routes.router, prefix=settings.API_PREFIX)
app.include_router(billing_routes.router, prefix=settings.API_PREFIX)
app.include_router(billing_routes.admin_router, prefix=settings.API_PREFIX)
app.include_router(credit_routes.router, prefix=settings.API_PREFIX)
app.include_router(api_key_routes.router, prefix=settings.API_PREFIX)
app.include_router(admin_settings_routes.router, prefix=settings.API_PREFIX)
app.include_router(admin_insights_routes.router, prefix=settings.API_PREFIX)
app.include_router(admin_module_routes.router, prefix=settings.API_PREFIX)
app.include_router(admin_report_files_routes.router, prefix=settings.API_PREFIX)
app.include_router(admin_share_routes.router, prefix=settings.API_PREFIX)
app.include_router(admin_routes.router, prefix=settings.API_PREFIX)
app.include_router(wordpress_routes.router, prefix=settings.API_PREFIX)
app.include_router(insights_routes.router, prefix=settings.API_PREFIX)


@app.get("/")
def home():
    return {
        "message": "Welcome to AI SEO Automation Platform",
        "status": "running",
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "application": settings.APP_NAME,
    }
