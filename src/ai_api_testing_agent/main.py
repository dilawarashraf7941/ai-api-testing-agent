"""FastAPI application factory."""

from fastapi import FastAPI

from ai_api_testing_agent.api.error_handlers import register_error_handlers
from ai_api_testing_agent.api.routes.health import router as health_router
from ai_api_testing_agent.api.routes.specifications import router as specifications_router
from ai_api_testing_agent.api.routes.test_cases import router as test_cases_router
from ai_api_testing_agent.api.routes.test_runs import router as test_runs_router
from ai_api_testing_agent.config.logging import configure_logging
from ai_api_testing_agent.config.settings import get_settings


def create_app() -> FastAPI:
    """Create and configure the application without performing external I/O."""
    settings = get_settings()
    configure_logging(settings)

    application = FastAPI(
        title="AI API Testing Agent",
        version="0.1.0",
        description="Security-conscious API testing agent.",
    )
    register_error_handlers(application)
    application.include_router(health_router)
    application.include_router(specifications_router)
    application.include_router(test_cases_router)
    application.include_router(test_runs_router)
    return application


app = create_app()
