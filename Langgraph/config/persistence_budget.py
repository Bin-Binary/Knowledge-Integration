# /config/persistence_budget.py
"""持久化与常驻内存治理配置（D3 / D4 / D10）：从 execution_budget.py 剥离的同级轻量模块。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Literal

from pydantic import BaseModel, ConfigDict, Field

CheckpointBackendKind = Literal["memory", "sqlite"]


class GcConfig(BaseModel):
    """会话级磁盘回收调度（D4）"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    on_startup: bool = Field(default=True, description="启动时是否先扫一遍")
    cron: str = Field(default="03:00", pattern=r"^\d{2}:\d{2}$", description="每日 GC 触发时刻 HH:MM")
    default_risk_profile: str = Field(
        default="PARAMETRIC_DYNAMIC",
        description="会话未声明 risk_profile 时落用的默认档",
    )
    archive_path: str = Field(
        default="./data/gc_archive/sessions.jsonl",
        min_length=1,
        description="会话回收前指标归档落盘路径（JSONL）",
    )


class CheckpointConfig(BaseModel):
    """线程级检查点后端选择（D3）"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    backend: CheckpointBackendKind = Field(default="sqlite", description="检查点后端类型，注册表按此键自发现")
    sqlite_path: str = Field(
        default="./data/checkpoints/agent_threads.sqlite",
        min_length=1,
        description="SQLite 检查点文件路径（相对项目根目录或绝对路径，由 opener_params 归一化）",
    )

    max_checkpoints_per_thread: int = Field(
        default=24, ge=2, le=4096,
        description="单 thread 快照数上限：超过即裁剪，只保留最近 K 个 superstep",
    )
    keep_last_checkpoints: int = Field(
        default=6, ge=1, le=512,
        description="裁剪时保留的最近 superstep 快照数（K）",
    )
    max_thread_bytes: int = Field(
        default=16 * 1024 * 1024, ge=65536,
        description="单 thread 检查点字节上限（默认 16MB），与快照数上限取或关系",
    )
    vacuum_threshold_mb: int = Field(
        default=200, ge=1, le=65536,
        description="库体积超过该值后执行一次性 VACUUM 回收空闲页（MB）",
    )
    warn_size_mb: int = Field(
        default=200, ge=1, le=65536,
        description="库文件或 WAL 体积超过该值即打告警日志（MB）",
    )

    def resolved_sqlite_path(self) -> str:
        """归一化为绝对路径：相对路径以项目根目录为基准（config/ 的上级目录）"""
        path = Path(self.sqlite_path).expanduser()
        if path.is_absolute():
            return str(path)
        return str((Path(__file__).resolve().parent.parent / path).resolve())

    def opener_params(self) -> Dict[str, Any]:
        """检查点打开器候选参数：新增后端专属旋钮时只在此追加一行，注册表按签名自适应取用"""
        return {"sqlite_path": self.resolved_sqlite_path()}


class L3MemoryConfig(BaseModel):
    """L3 用户级记忆存储（D10）：复合身份键 + 事件溯源 + 每日折叠"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    enabled: bool = Field(default=True, description="L3 总开关；请求未传 user_id 时仍自动降级关闭")
    root: str = Field(
        default="./data/user_memory",
        min_length=1,
        description="用户级记忆根目录（相对项目根目录或绝对路径）",
    )
    salt: str = Field(
        default="isomorphic-l3",
        min_length=1,
        description="user_key 哈希盐：换盐即换命名空间，明文 PII 永不落目录名",
    )
    retention_days: int = Field(
        default=180, ge=1, le=3650, description="事件流保留天数，超期按月归档、不参与折叠"
    )
    fold_cron: str = Field(
        default="03:00", pattern=r"^\d{2}:\d{2}$", description="每日画像折叠触发时刻 HH:MM"
    )
    fold_on_startup: bool = Field(default=True, description="启动时是否先折叠一遍")

    def resolved_root(self) -> str:
        """归一化为绝对路径：相对路径以项目根目录为基准（config/ 的上级目录）"""
        path = Path(self.root).expanduser()
        if path.is_absolute():
            return str(path)
        return str((Path(__file__).resolve().parent.parent / path).resolve())


__all__ = ["CheckpointBackendKind", "CheckpointConfig", "GcConfig", "L3MemoryConfig"]