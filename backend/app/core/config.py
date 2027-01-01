from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # JWT
    jwt_secret_key: str = "dev-only-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    # Server (matches the /api proxy target in frontend/vite.config.ts)
    host: str = "0.0.0.0"
    port: int = 8000

    # Allowed frontend origins for CORS
    cors_origins: list[str] = [
        "http://localhost",
        "http://127.0.0.1",
        "http://localhost:80",
        "http://localhost:5173",
    ]

    # Allowed user roles for RBAC checks
    valid_roles: list[str] = [
        "support_agent",
        "technical_approver",
        "knowledge_steward",
        "administrator",
    ]

    # Default administrator account seeded on startup
    seed_admin_email: str = "admin@example.com"
    seed_admin_password: str = "Admin@123"
    allow_public_registration: bool = False

    # Gemini API (CRM-78)
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"


settings = Settings()
