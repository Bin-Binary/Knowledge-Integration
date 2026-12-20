# /components/internal_knowledge/config.py
"""域内知识库内聚配置：强类型不可变模型 + REPO_ROOT 路径锚定 + NLTK 语料安全挂载。"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, Optional

import yaml
from pydantic import Field

from schemas.base import ImmutableSchema

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "config" / "frame_knowledge.yaml"

ENV_VAULT_ROOT = "FRAME_VAULT_ROOT"
ENV_NLTK_DATA = "NLTK_DATA"
DEFAULT_VAULT_ROOT = "../workspace/knowledge_vault/frame_vault"
DEFAULT_NLTK_DATA_DIR = "../workspace/resources/nltk_data"
DEFAULT_XML_EXPORT_DIR = "../workspace/knowledge_vault/frame_vault_export"


class StorageConfig(ImmutableSchema):
    """存储卷配置：vault_root 与 nltk_data_dir 均为数据卷，严禁落在组件源码目录"""

    vault_root: str = DEFAULT_VAULT_ROOT
    nltk_data_dir: str = DEFAULT_NLTK_DATA_DIR
    overload_info_threshold: int = Field(default=15, ge=1)
    hard_delete: bool = False


class ExportConfig(ImmutableSchema):
    """离线 XML 投影配置：导出目录、缩进与框架名排序，全部经配置收口"""

    xml_output_dir: str = DEFAULT_XML_EXPORT_DIR
    xml_filename: str = "frameset.xml"
    xml_indent_chars: int = Field(default=2, ge=0, le=8)
    include_draft: bool = False


class ActivationScoreConfig(ImmutableSchema):
    """双轨计分权重（零硬编码）"""

    exact_match: float = 1.0
    lemma_match: float = 0.9
    bigram_max: float = 0.6
    bilingual_bonus: float = 0.3
    parent_absorb_ratio: float = 0.5


class ActivationThresholdConfig(ImmutableSchema):
    """四步收敛阈值（零硬编码）"""

    deterministic_min_score: float = 0.55
    relative_margin_ratio: float = 0.65
    vector_min_similarity: float = 0.72


class ActivationConfig(ImmutableSchema):
    """激活流水线三槽位默认插件名与扩散参数"""

    active_normalizer: str = "bilingual_wordnet"
    active_converger: str = "four_step_convergence"
    active_renderer: str = "markdown_cognitive_prefix"
    include_draft: bool = False
    max_hops: int = Field(default=2, ge=0)
    max_entry_frames: int = Field(default=3, ge=1)
    scores: ActivationScoreConfig = Field(default_factory=ActivationScoreConfig)
    thresholds: ActivationThresholdConfig = Field(
        default_factory=ActivationThresholdConfig
    )


class OrganizationConfig(ImmutableSchema):
    """组织阶段配置：质量准入阈值、并发上限与抽取输入裁剪（零硬编码）"""

    quality_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    min_valid_length: int = Field(default=20, ge=1)
    max_concurrency: int = Field(default=5, ge=1)
    extraction_max_input_chars: int = Field(default=2400, ge=1)
    organize_timeout_seconds: Optional[float] = None


class FrameKnowledgeConfig(ImmutableSchema):
    """内聚配置根模型：storage + activation + organization 三大配置域"""

    storage: StorageConfig = Field(default_factory=StorageConfig)
    activation: ActivationConfig = Field(default_factory=ActivationConfig)
    organization: OrganizationConfig = Field(default_factory=OrganizationConfig)
    export: ExportConfig = Field(default_factory=ExportConfig)


def resolve_repo_relative_path(raw_path: str | Path) -> Path:
    """绝对路径直接规范化；相对路径严格相对 REPO_ROOT 解析（彻底消除 cwd 漂移）"""
    path = Path(raw_path).expanduser()
    if path.is_absolute():
        return path.resolve()
    return (REPO_ROOT / path).resolve()


def _load_yaml_payload(config_path: Path) -> Optional[Dict[str, Any]]:
    """读取 YAML 配置；文件缺失返回 None，空文件或非映射结构返回空字典"""
    if not config_path.is_file():
        return None
    data = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _with_env_overrides(config: FrameKnowledgeConfig) -> FrameKnowledgeConfig:
    """环境变量优先覆写数据卷路径（FRAME_VAULT_ROOT / NLTK_DATA）"""
    updates: Dict[str, str] = {}
    env_vault = os.environ.get(ENV_VAULT_ROOT)
    env_nltk = os.environ.get(ENV_NLTK_DATA)
    if env_vault:
        updates["vault_root"] = env_vault
    if env_nltk:
        updates["nltk_data_dir"] = env_nltk
    if not updates:
        return config
    storage = config.storage.model_copy(update=updates)
    return config.model_copy(update={"storage": storage})


def load_frame_knowledge_config(
    config_path: Optional[str | Path] = None,
) -> FrameKnowledgeConfig:
    """优先加载指定路径，其次 DEFAULT_CONFIG_PATH；缺失时回退默认实例并应用环境覆写"""
    path = Path(config_path) if config_path is not None else DEFAULT_CONFIG_PATH
    payload = _load_yaml_payload(path)
    if payload is None:
        config = FrameKnowledgeConfig()
    else:
        config = FrameKnowledgeConfig.model_validate(payload)
    return _with_env_overrides(config)


def bind_nltk_data_path(nltk_data_dir: str | Path) -> None:
    """把解析后的 nltk_data 绝对路径幂等插入 nltk.data.path 首位"""
    try:
        import nltk
    except ImportError:
        return
    resolved = str(resolve_repo_relative_path(nltk_data_dir))
    if resolved in nltk.data.path:
        nltk.data.path.remove(resolved)
    nltk.data.path.insert(0, resolved)