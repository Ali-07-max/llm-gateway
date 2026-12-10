"""OpenAI-compatible gateway error response schemas."""

from pydantic import BaseModel


class GatewayErrorDetail(BaseModel):
    message: str
    type: str
    code: str
    param: str | None = None


class GatewayErrorResponse(BaseModel):
    error: GatewayErrorDetail
    request_id: str
