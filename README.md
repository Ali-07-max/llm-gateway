
# LLM Gateway with Intelligent Fallback Routing

A centralized LLM gateway designed to provide a unified API for accessing
multiple language model providers, with intelligent routing and failure recovery.

## Project status

The project is under active development.

### Implemented foundations

- FastAPI application foundation and application factory.
- Liveness and database readiness endpoints.
- Asynchronous PostgreSQL connection using SQLAlchemy.
- Fifteen SQLAlchemy database models.
- Alembic migration configuration and initial schema migration.
- Database constraints, indexes and relationships.
- API contract and security design documentation.
- Initial unit tests and code-quality configuration.

Provider execution, intelligent routing, automatic fallback and runtime
observability are part of the planned implementation, not yet completed.

## Technology stack

- Python
- FastAPI
- PostgreSQL
- SQLAlchemy (asyncio)
- Alembic
- Pydantic Settings
- Pytest
- Ruff

## Project structure

```text
llm-gateway/
├── alembic/             # Database migrations
├── database/schema/     # Original SQL schema
├── docs/                # API and security documentation
├── src/llm_gateway/
│   ├── api/             # API routes
│   ├── core/            # Application configuration
│   ├── db/              # Database session and ORM models
│   ├── providers/       # Provider integration package
│   ├── routing/         # Routing package
│   └── schemas/         # Request and response schemas
├── tests/               # Automated tests
├── alembic.ini
└── pyproject.toml