from __future__ import annotations

import json
from pathlib import Path
from pydantic import BaseModel, Field

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "default.json"

class StorageConfig(BaseModel):
    workspace_dir: str = ""
    frames_subdir: str = "frames"
    instances_subdir: str = "instances"
    mwes_file: str = "lexicon/mwes.json"
    lus_file: str = "lexicon/lus.json"

    @property
    def workspace_path(self) -> Path:
        if not self.workspace_dir:
            raise ValueError("storage.workspace_dir 尚未配置，请先运行 scripts/configure_engine.py -w <path>")
        return Path(self.workspace_dir).resolve()

    @property
    def frames_path(self) -> Path:
        return self.workspace_path / self.frames_subdir

    @property
    def instances_path(self) -> Path:
        return self.workspace_path / self.instances_subdir

    @property
    def mwes_path(self) -> Path:
        return self.workspace_path / self.mwes_file

    @property
    def lus_path(self) -> Path:
        return self.workspace_path / self.lus_file

class LifecycleConfig(BaseModel):
    promotion_threshold: int = Field(default=3, ge=1)
    zombie_ttl_days: int = Field(default=30, ge=1)
    context_window_size: int = Field(default=2, ge=0)

class NLPConfig(BaseModel):
    spacy_model: str = "zh_core_web_sm"

class LLMConfig(BaseModel):
    provider: str = "openai_compatible"
    base_url: str = "https://openai.com"
    api_key_env: str = "OPENAI_API_KEY"
    fast_model: str = "gpt-4o-mini"
    reasoning_model: str = "gpt-4o"
    temperature: float = Field(default=0.1, ge=0.0, le=2.0)
    enable_web_search: bool = True

class EngineConfig(BaseModel):
    """总配置根对象：解析 default.json 并按子包拆分为独立配置块供引擎注入"""
    storage: StorageConfig = Field(default_factory=StorageConfig)
    lifecycle: LifecycleConfig = Field(default_factory=LifecycleConfig)
    nlp: NLPConfig = Field(default_factory=NLPConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)

    @classmethod
    def load(cls, config_path: str | Path = DEFAULT_CONFIG_PATH) -> "EngineConfig":
        path = Path(config_path)
        if not path.exists():
            return cls()
        content = path.read_text(encoding="utf-8").strip()
        return cls.model_validate_json(content) if content else cls()

    def save(self, config_path: str | Path = DEFAULT_CONFIG_PATH) -> None:
        path = Path(config_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
