from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    SECRET_KEY: str = "llm-finetune-secret-key-change-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24小时
    DATABASE_URL: str = "sqlite+aiosqlite:///./llm_platform.db"
    UPLOAD_DIR: str = "./uploads"
    MODELS_DIR: str = "./models"

settings = Settings()
