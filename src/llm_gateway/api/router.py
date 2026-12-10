from fastapi import APIRouter

from llm_gateway.api.routes.health import router as health_router

api_router = APIRouter()

api_router.include_router(health_router)
