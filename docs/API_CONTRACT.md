
# LLM Gateway — API Contract

## 1. Overview

The gateway exposes a unified API for applications
to communicate with multiple LLM providers.

Provider integrations are hidden behind a standardized
request and response contract.

## 2. Public Endpoints

| Method | Endpoint | Description |
| POST | /v1/chat/completions | Generate chat completion |
| GET | /v1/models | List logical gateway models |
| GET | /health/live | Liveness check |
| GET | /health/ready | Readiness check |

## 3. Administrative Endpoints

| Method | Endpoint | Description |
| POST | /admin/v1/api-keys | Create API key |
| GET | /admin/v1/api-keys | List API keys |
| DELETE | /admin/v1/api-keys/{id} | Revoke API key |
| GET | /admin/v1/providers | List providers |
| PATCH | /admin/v1/providers/{id} | Update provider |
| GET | /admin/v1/models | List provider models |
| GET | /admin/v1/requests | Inspect requests |
| GET | /admin/v1/usage | Inspect usage |
| GET | /admin/v1/budgets | Inspect budgets |
| GET | /admin/v1/providers/health | Provider health |

## 4. Authentication

Protected endpoints require:

Authorization: Bearer <gateway_api_key>

Provider API credentials must never be exposed
to gateway clients.

## 5. Chat Completion Request

Endpoint:
POST /v1/chat/completions

Required fields:
- model
- messages

Optional fields:
- temperature
- max_tokens
- stream
- provider

The model field identifies a logical gateway model.

Provider is a gateway-specific routing hint.

## 6. Response Format

Responses follow an OpenAI-compatible chat
completion structure.

Gateway-specific metadata may include:
- request_id
- provider
- actual_model
- fallback_used
- attempt_count

## 7. Streaming

Streaming uses Server-Sent Events (SSE).

The stream ends with:

data: [DONE]

Fallback must occur before response output begins.

## 8. Error Response

{
  "error": {
    "message": "Human-readable error",
    "type": "error_type",
    "code": "error_code",
    "param": null
  },
  "request_id": "req_example"
}

## 9. HTTP Status Codes

400 - Bad Request
401 - Unauthorized
403 - Forbidden
404 - Not Found
408 - Request Timeout
429 - Rate Limited or Budget Exceeded
502 - Provider Error
503 - Provider Unavailable
504 - Gateway Timeout

## 10. Security

- Never expose provider credentials.
- Never return stored API key hashes.
- Sanitize provider error messages.
- Validate requests using Pydantic.
- Enforce authorization before provider execution.
- Avoid storing raw prompts in operational logs.
