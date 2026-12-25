from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "AN-Mustashar API"
    environment: str = "development"
    api_prefix: str = "/api/v1"
    allowed_origins: str = "https://abaalfadhel.github.io"

    owner_access_token: str = ""
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-chat"

    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = "dtZya8QgrkOnEbmiQOmI"
    elevenlabs_model_id: str = "eleven_multilingual_v2"

    telegram_bot_token: str = ""
    telegram_owner_id: int = 0
    public_api_base_url: str = ""
    public_display_url: str = "https://abaalfadhel.github.io/AN-Mustashar/display.html"

    max_input_chars: int = 2500
    max_output_tokens: int = 450
    request_timeout_seconds: float = 35.0
    rate_limit_per_minute: int = 45

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]

settings = Settings()
