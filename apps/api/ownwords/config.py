from pathlib import Path
import shutil
from typing import Literal
from functools import lru_cache
from pydantic import SecretStr, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / '.env', extra='ignore')
    app_mode: str = 'local'
    auth_enabled: bool = False
    v3_links_enabled: bool = True
    v3_review_enabled: bool = True
    v3_groups_enabled: bool = True
    v31_learning_enabled: bool = True
    v32_scene_library_enabled: bool = True
    v32_intent_confirmation_enabled: bool = True
    v32_intent_assist_enabled: bool = True
    v32_intent_practice_enabled: bool = True
    v3_semantic_enabled: bool = False
    v3_link_owners: str = ''

    ios_app_enabled: bool = False
    auth_daily_ai_calls: int = Field(default=30,ge=1,le=10000)
    ai_daily_token_budget: int = Field(default=1000000,ge=1000,le=100000000)
    auth_max_pending_jobs: int = Field(default=2,ge=1,le=10)
    auth_audio_storage_mb: int = Field(default=512,ge=24,le=10240)
    mobile_access_profile: Literal['lan','tailscale','server'] = 'lan'
    storage_root: Path = ROOT / 'data'
    database_url: str = ''
    app_allowed_origins: str = 'http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000'
    stt_provider: Literal['cloud','local'] = 'cloud'
    whisper_model_path: str = ''
    whisper_preview_model_path: str = ''
    whisper_draft_model_path: str = ''
    whisper_cli: str = 'whisper-cli'
    ffmpeg_path: str = 'ffmpeg'
    stt_base_url: str = ''
    stt_model: str = ''
    stt_api_key: SecretStr = SecretStr('')
    stt_timeout_seconds: int = 120
    max_audio_mb: int = 24
    text_base_url: str = ''
    text_model: str = ''
    text_api_key: SecretStr = SecretStr('')
    text_timeout_seconds: int = Field(default=90, ge=10, le=300)
    text_json_mode: bool = True

    def scene_library_enabled(self, owner_id: str) -> bool:
        return self.v32_scene_library_enabled and self.learning_enabled(owner_id)

    def intent_confirmation_enabled(self, owner_id: str) -> bool:
        return self.v32_intent_confirmation_enabled and self.scene_library_enabled(owner_id)

    def intent_assist_enabled(self, owner_id: str) -> bool:
        return self.v32_intent_assist_enabled and self.intent_confirmation_enabled(owner_id)

    def intent_practice_enabled(self, owner_id: str) -> bool:
        return self.v32_intent_practice_enabled and self.scene_library_enabled(owner_id)

    def learning_enabled(self, owner_id: str) -> bool:
        return self.v31_learning_enabled and self.groups_enabled(owner_id)

    def groups_enabled(self, owner_id: str) -> bool:
        return self.links_enabled(owner_id) and self.v3_review_enabled and self.v3_groups_enabled

    def links_enabled(self, owner_id: str) -> bool:
        allowed = {key.strip() for key in self.v3_link_owners.split(',') if key.strip()}
        return self.v3_links_enabled and (not allowed or owner_id in allowed)

    @property
    def text_configured(self) -> bool:
        return bool(self.text_base_url and self.text_model and self.text_api_key.get_secret_value())

    @property
    def db_url(self) -> str:
        return self.database_url or f'sqlite:///{self.storage_root.resolve() / "ownwords.sqlite3"}'

    @property
    def draft_dictation_available(self) -> bool:
        path = Path(self.whisper_draft_model_path).expanduser()
        return bool(path.is_file() and '.en.' not in path.name and '.en-' not in path.name
                    and shutil.which(self.whisper_cli) and shutil.which(self.ffmpeg_path))

    @property
    def preview_available(self) -> bool:
        return bool(self.stt_provider=='local' and self.stt_configured and self.whisper_preview_model_path and Path(self.whisper_preview_model_path).expanduser().is_file())

    @property
    def stt_configured(self) -> bool:
        if self.stt_provider == 'local':
            return bool(self.whisper_model_path and Path(self.whisper_model_path).expanduser().is_file() and shutil.which(self.whisper_cli) and shutil.which(self.ffmpeg_path))
        return bool(self.stt_base_url and self.stt_model and self.stt_api_key.get_secret_value())

@lru_cache
def get_settings() -> Settings:
    return Settings()
