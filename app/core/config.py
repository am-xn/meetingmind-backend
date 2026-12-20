import os
from functools import lru_cache
from pydantic import model_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    environment: str = "development"
    database_url: str = "sqlite:///./meetingmind.db"
    secret_key: str = "dev-secret-change-me"
    access_token_expire_minutes: int = 10080
    ai_provider: str = "demo"  # "anthropic" | "demo"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-5-20250929"
    google_client_id: str = ""
    frontend_origin: str = "http://localhost:3000"

    class Config:
        env_file = ".env"
        extra = "ignore"

    @model_validator(mode="after")
    def require_production_secret(self):
        if (
            self.environment.lower() == "production"
            and (
                self.secret_key == "dev-secret-change-me"
                or self.secret_key == "change-this-to-a-long-random-string"
                or len(self.secret_key) < 32
            )
        ):
            raise ValueError("SECRET_KEY must be at least 32 characters in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
