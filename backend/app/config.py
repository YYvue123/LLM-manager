import hashlib
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend 目录路径，用于 .env 定位
_BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    SECRET_KEY: str = "llm-finetune-secret-key-change-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24小时
    DATABASE_URL: str = "sqlite+aiosqlite:///./llm_platform.db"
    UPLOAD_DIR: str = "./uploads"
    MODELS_DIR: str = "./models"
    LOG_DIR: str = "./logs"
    LOG_LEVEL: str = "DEBUG"
    LOG_MAX_BYTES: int = 10 * 1024 * 1024  # 10MB
    LOG_BACKUP_COUNT: int = 5
    # GPU Mock：仅开发演示用。生产环境有显卡时应为 false，避免 nvidia-smi 不可用时展示假数据
    GPU_ALLOW_MOCK: bool = False
    # 可选：显式指定 nvidia-smi 路径（systemd 下 PATH 不含 /usr/bin 时可设 /usr/bin/nvidia-smi）
    NVIDIA_SMI_PATH: str = ""
    NPU_SMI_PATH: str = ""
    ASCEND_TRAIN_PYTHON: str = ""
    ASCEND_SERVING_PYTHON: str = ""
    ASCEND_XINFERENCE_WORKER: str = ""
    NVIDIA_XINFERENCE_WORKER: str = ""
    ROUTING_BUFFERED_STREAM_PREFIXES: str = "tinyllava-qwen"
    ROUTING_MAX_INFLIGHT_PER_MODEL: int = 4
    ROUTING_REQUEST_TIMEOUT_SECONDS: int = 180
    ROUTING_ATTEMPT_TIMEOUT_SECONDS: int = 60
    ROUTING_MAX_ATTEMPTS: int = 3
    ROUTING_FAILURE_THRESHOLD: int = 3
    ROUTING_CIRCUIT_SECONDS: int = 30
    ROUTING_LOG_RETENTION_DAYS: int = 7
    TRAINING_BACKEND: str = "simulated"
    TRAINING_RUNS_ROOT: str = "/data/HxProject/training/platform"
    TRAINING_DATA_ROOT: str = "/data/HxProject/training/uploads"
    TRAINING_SERVING_USER: str = "yunhao"
    TRAINING_NODE_HOST: str = "yunhao"
    TINYLLAVA_MODEL_PROFILES: str = str(_BACKEND_DIR.parent / "training/tinyllava/model-profiles.json")
    TINYLLAVA_TRAIN_PYTHON: str = "/data/HxProject/envs/tinyllava_factory/bin/python"
    # 留空时使用 HXPROJECT_ROOT/TinyLLaVA_Factory；该目录不存在时再找本机已有 checkout
    TINYLLAVA_FACTORY_ROOT: str = ""
    HXPROJECT_ROOT: str = "/data/HxProject"
    HXPROJECT_RUNNER_CONFIG: str = "/data/HxProject/Tinyllava_vllm/run/models.nvidia.json"
    HXPROJECT_RUNNER_CONFIG_ASCEND: str = ""
    HXPROJECT_XINFERENCE_ENDPOINT: str = ""
    HXPROJECT_XINFERENCE_ENDPOINT_ASCEND: str = ""
    HXPROJECT_XINFERENCE_ADVERTISE_ENDPOINT: str = ""
    HXPROJECT_INFERENCE_PROXY_ENDPOINT: str = ""
    INFERENCE_API_KEY: str = ""


settings = Settings()


def get_inference_api_key() -> str:
    """Use an explicit key when configured, while keeping upgraded deployments callable."""
    configured = (settings.INFERENCE_API_KEY or "").strip()
    if configured:
        return configured
    digest = hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).hexdigest()
    return f"llm-{digest}"
