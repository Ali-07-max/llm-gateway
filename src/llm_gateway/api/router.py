from fastapi import APIRouter

from llm_gateway.api.routes.chat import router as chat_router
from llm_gateway.api.routes.health import router as health_router

api_router = APIRouter()

api_router.include_router(health_router)
api_router.include_router(chat_router)
