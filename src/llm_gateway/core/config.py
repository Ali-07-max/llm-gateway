from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    """
    Central application configuration.

    Loads configuration from environment variables
    and the local .env file.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application settings
    app_name: str = "LLM Gateway"
    app_version: str = "0.1.0"
    environment: str = "development"
    debug: bool = True

    # PostgreSQL configuration
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_db: str = "llm_gateway"
    postgres_user: str = "llm_gateway"
    postgres_password: SecretStr

    # SQLAlchemy configuration
    database_echo: bool = False

    @property
    def database_url(self) -> URL:
        """
        Construct a SQLAlchemy database URL safely.

        URL.create handles special characters in credentials.
        """

        return URL.create(
            drivername="postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    """
    Return a cached application settings instance.
    """

    return Settings()
