from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional
from decimal import Decimal


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    # Frontend Config
    FRONTEND_URL: str

    # LLM Provider
    PROVIDER: str

    # Azure OpenAI Config
    AZURE_API_VERSION: str
    AZURE_ENDPOINT: str
    AZURE_API_KEY: str
    AZURE_DEPLOYMENT_NAME: str
    AZURE_EMBEDDING_DEPLOYMENT_NAME: str

    # Qdrant Config
    QDRANT_URL: str
    QDRANT_API_KEY: Optional[SecretStr] = None
    QDRANT_COLLECTION_NAME: str

    # Langfuse Config
    LANGFUSE_SECRET_KEY: str
    LANGFUSE_PUBLIC_KEY: str
    LANGFUSE_HOST: str

    # Auth0 Config
    AUTH0_DOMAIN: Optional[str] = None
    AUTH0_AUDIENCE: Optional[str] = None

    # Supabase Config
    SUPABASE_URL: Optional[str] = None
    SUPABASE_SERVICE_ROLE_KEY: Optional[str] = None

    # LiteLLM Proxy Config
    LITELLM_URL: str = "http://litellm:4000"
    LITELLM_MASTER_KEY: Optional[SecretStr] = None
    LOCAL_COMPOSE_SECURITY: bool = False
    DEFAULT_USER_BUDGET: Decimal = Decimal("10.00")
    DEFAULT_BUDGET_DURATION: str = "30d"

    @field_validator("QDRANT_API_KEY", "LITELLM_MASTER_KEY")
    @classmethod
    def reject_blank_keys(cls, value: Optional[SecretStr]) -> Optional[SecretStr]:
        if value is not None:
            raw = value.get_secret_value()
            if not raw or any(char.isspace() for char in raw):
                raise ValueError(
                    "Service credential must not be empty or contain whitespace"
                )
        return value

    @model_validator(mode="after")
    def validate_local_compose_security(self) -> "Settings":
        # Existing non-Compose deployments may use other service configuration.
        # Enforcing authenticated Qdrant there requires coordinated server rollout.
        if self.LOCAL_COMPOSE_SECURITY:
            qdrant_key = self.QDRANT_API_KEY
            master_key = self.LITELLM_MASTER_KEY
            if qdrant_key is None or len(qdrant_key.get_secret_value()) < 32:
                raise ValueError("Local Compose requires a strong QDRANT_API_KEY")
            if (
                master_key is None
                or not master_key.get_secret_value().startswith("sk-")
                or len(master_key.get_secret_value()) < 35
            ):
                raise ValueError(
                    "Local Compose requires a strong sk- prefixed LITELLM_MASTER_KEY"
                )
            if qdrant_key.get_secret_value() == master_key.get_secret_value():
                raise ValueError("Local Compose service credentials must be distinct")
        return self

    def require_litellm_master_key(self) -> str:
        if self.LITELLM_MASTER_KEY is None:
            raise ValueError("LiteLLM master key is not configured")
        return self.LITELLM_MASTER_KEY.get_secret_value()


settings = Settings()
