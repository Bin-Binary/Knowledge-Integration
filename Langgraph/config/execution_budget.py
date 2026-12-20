# /config/execution_budget.py
"""执行预算与持久化治理配置（D1 ~ D16 对齐规范的配置载体）。

本模块只承载"一次任务该花多少预算"与"状态该存多久"两类参数，保持单一职责：
- 能力描述（system_prompt / backend_profile / allowed_roots 等）仍留在能力定义处，不进入本模块；
- 新增预算旋钮时只需在本模块追加字段，装配层按字段名自适应透传，无需改动上层传参签名。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from config.persistence_budget import (
    CheckpointBackendKind,
    CheckpointConfig,
    GcConfig,
    L3MemoryConfig,
)

ComplexityLevel = Literal["low", "medium", "high"]

_COMPLEXITY_LEVELS: tuple[str, ...] = ("low", "medium", "high")


class BudgetDefaults(BaseModel):
    """四级层级键全部 miss 时的兜底预算（dispatcher / planner 消费）"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    max_concurrency: int = Field(default=4, ge=1, le=32, description="DAG 并发派发上限")
    max_replans: int = Field(default=3, ge=0, le=20, description="重规划次数上限")
    max_step_relays: int = Field(default=3, ge=0, le=64, description="单步滚动接力上限")
    max_probe_rounds: int = Field(default=3, ge=1, le=32, description="planner 勘探轮次上限")
    max_probe_obs_chars: int = Field(default=3000, ge=500, le=65536, description="单次探测观测字符上限")
    max_recovery_attempts: int = Field(default=3, ge=0, le=20, description="图节点异常恢复重试上限")
    memory_recall_top_k: int = Field(default=5, ge=1, le=20, description="记忆召回返回条数上限")
    router_min_confidence_threshold: float = Field(default=0.7, ge=0.0, le=1.0, description="意图路由最低置信度准入阈值")


class WorkerBudgetDefaults(BaseModel):
    """子代理运行预算默认值（注入 DeepWorkerSpec，按字段名自适应透传）"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    max_rounds: int = Field(default=24, ge=1, le=200, description="子代理 ReAct 轮次预算")
    recursion_limit: int = Field(default=120, ge=10, le=2000, description="LangGraph 递归硬上限（静态兜底）")
    recursion_per_round: int = Field(
        default=4, ge=2, le=20, description="单轮 ReAct 折合 superstep 数，保证软熔断先于硬递归触发"
    )
    in_task_keep_recent: int = Field(default=16, ge=2, le=200, description="任务内工具消息保留条数")
    tool_msg_threshold: int = Field(default=500, ge=100, le=100000, description="单条工具消息压缩阈值（字符）")
    max_context_bytes: int = Field(default=32768, ge=4096, le=262144, description="单轮上下文控熵字节阈值")
    max_read_file_chars: int = Field(default=6000, ge=500, le=65536,
                                     description="单次只读工具输出字符上限（落消息前截断）")
    max_parallel_reads: int = Field(default=4, ge=1, le=32, description="同轮只读工具并发上限")
    enable_read_cache: bool = Field(default=True, description="只读工具结果缓存开关")
    baseline_ttl_seconds: Dict[str, int] = Field(
        default_factory=lambda: {"HIGHLY_COMPRESSED": 300, "PARAMETRIC_DYNAMIC": 1800,
                                 "IMMUNE_OR_STATIC": 86400},
        description="运行期控制环基线防反噬时效墙（秒），独立于磁盘 GC 的 ttl_by_risk_profile",
    )

    def spec_overrides(self) -> Dict[str, Any]:
        """输出可直接注入 DeepWorkerSpec 的预算字段映射（键名必须与 spec 字段同名，装配层自适应透传）"""
        return {
            "max_rounds": self.max_rounds,
            "recursion_limit": self.recursion_limit,
            "recursion_per_round": self.recursion_per_round,
            "in_task_keep_recent": self.in_task_keep_recent,
            "tool_msg_threshold": self.tool_msg_threshold,
            "max_context_bytes": self.max_context_bytes,
            "max_read_file_chars": self.max_read_file_chars,
            "max_parallel_reads": self.max_parallel_reads,
            "enable_read_cache": self.enable_read_cache,
            "baseline_ttl_seconds": dict(self.baseline_ttl_seconds),
        }


class PolicyGateConfig(BaseModel):
    """层级键生效门禁（D16）：每层独立判定，不合格逐层回退"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    min_confidence: float = Field(default=0.7, ge=0.0, le=1.0)
    min_sample_size: int = Field(default=20, ge=0)


class ThreadReuseConfig(BaseModel):
    """线程级 thread_id 语义与轮次裁剪（D9）"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    reuse: bool = Field(default=True, description="是否复用 session_id 作为 thread_id")
    keep_recent_turns: int = Field(default=4, ge=4, le=20, description="保留轮数，硬下限 4 与意图窗口对齐")
    trim_on_each_turn: bool = Field(default=True, description="每轮注入前是否裁剪历史消息")


class MemoryGovernanceConfig(BaseModel):
    """常驻内存上界（D4）：真凶是内存而非磁盘 TTL"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    index_cache_max: int = Field(default=512, ge=32, le=8192, description="单会话文档索引 LRU 上界")
    pool_max_cached: int = Field(default=128, ge=8, le=1024, description="SessionVaultPool 池内 storage 上限")


class ExecutionBudgetConfig(BaseModel):
    """执行预算与持久化治理根配置（不可变，加载期即校验数值域）"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    static_table: Dict[str, int] = Field(default_factory=lambda: {"low": 8, "medium": 24, "high": 48},
                                        description="level_3 兜底轮次表（按 effective_complexity 查表）")
    defaults: BudgetDefaults = Field(default_factory=BudgetDefaults)
    worker: WorkerBudgetDefaults = Field(default_factory=WorkerBudgetDefaults)
    policy_path: str = Field(default="config/budget_policy.json", min_length=1)
    complexity_policy_path: str = Field(default="config/complexity_policy.json", min_length=1)
    task_type_catalog_path: str = Field(
        default="config/task_type_catalog.json", min_length=1, description="D12 任务类型白名单文件"
    )
    policy_gate: PolicyGateConfig = Field(default_factory=PolicyGateConfig)
    ttl_by_risk_profile: Dict[str, int] = Field(
        default_factory=lambda: {"HIGHLY_COMPRESSED": 86400, "PARAMETRIC_DYNAMIC": 1209600,
                                 "IMMUNE_OR_STATIC": 7776000, "dag_checkpoint_step": 604800},
        description="会话级 TTL（秒）：risk_profile 三档 + dag 检查点档",
    )
    gc: GcConfig = Field(default_factory=GcConfig)
    memory: MemoryGovernanceConfig = Field(default_factory=MemoryGovernanceConfig)
    thread: ThreadReuseConfig = Field(default_factory=ThreadReuseConfig)
    checkpoint: CheckpointConfig = Field(default_factory=CheckpointConfig)
    l3: L3MemoryConfig = Field(default_factory=L3MemoryConfig)

    @field_validator("static_table")
    @classmethod
    def _validate_static_table(cls, v: Dict[str, int]) -> Dict[str, int]:
        missing = [level for level in _COMPLEXITY_LEVELS if level not in v]
        extra = [key for key in v if key not in _COMPLEXITY_LEVELS]
        if missing or extra:
            raise ValueError(
                f"static_table 必须且仅能包含 {list(_COMPLEXITY_LEVELS)}，缺失={missing}，多余={extra}"
            )
        if any(int(v[level]) < 1 for level in _COMPLEXITY_LEVELS):
            raise ValueError("static_table 的轮次预算必须 >= 1")
        return {level: int(v[level]) for level in _COMPLEXITY_LEVELS}

    @field_validator("ttl_by_risk_profile")
    @classmethod
    def _validate_ttl(cls, v: Dict[str, int]) -> Dict[str, int]:
        if not v:
            raise ValueError("ttl_by_risk_profile 不能为空")
        for key, seconds in v.items():
            if int(seconds) <= 0:
                raise ValueError(f"ttl_by_risk_profile['{key}'] 必须为正整数秒")
        return {key: int(seconds) for key, seconds in v.items()}

    def rounds_for(self, complexity: str) -> int:
        """level_3 兜底：按复杂度取静态轮次；未知复杂度按 medium 处理（永不欠预算）"""
        return self.static_table.get(complexity, self.static_table["medium"])

    @staticmethod
    def _resolve_project_path(relative: str) -> str:
        """归一化为绝对路径：相对路径以项目根目录为基准（config/ 的上级目录）"""
        path = Path(relative).expanduser()
        if path.is_absolute():
            return str(path)
        return str((Path(__file__).resolve().parent.parent / path).resolve())

    def resolved_policy_path(self) -> str:
        """level_2 冷启动种子文件绝对路径"""
        return self._resolve_project_path(self.policy_path)

    def resolved_complexity_policy_path(self) -> str:
        """D13 复杂度派生策略文件绝对路径"""
        return self._resolve_project_path(self.complexity_policy_path)

    def resolved_task_type_catalog_path(self) -> str:
        """D12 任务类型白名单文件绝对路径"""
        return self._resolve_project_path(self.task_type_catalog_path)

    def default_allocations(self) -> Dict[str, Any]:
        """汇聚 20 项业务预算静态默认值（level_3 兜底底座 + 合法键白名单）"""
        ttl = self.worker.baseline_ttl_seconds
        return {
            "max_probe_rounds": self.defaults.max_probe_rounds,
            "max_probe_obs_chars": self.defaults.max_probe_obs_chars,
            "max_concurrency": self.defaults.max_concurrency,
            "max_worker_rounds": self.worker.max_rounds,
            "max_step_relays": self.defaults.max_step_relays,
            "max_replans": self.defaults.max_replans,
            "max_recovery_attempts": self.defaults.max_recovery_attempts,
            "max_context_bytes": self.worker.max_context_bytes,
            "max_read_file_chars": self.worker.max_read_file_chars,
            "max_parallel_reads": self.worker.max_parallel_reads,
            "tool_msg_threshold": self.worker.tool_msg_threshold,
            "in_task_keep_recent": self.worker.in_task_keep_recent,
            "keep_recent_turns": self.thread.keep_recent_turns,
            "memory_recall_top_k": self.defaults.memory_recall_top_k,
            "baseline_ttl_highly_compressed": float(ttl.get("HIGHLY_COMPRESSED", 300)),
            "baseline_ttl_parametric_dynamic": float(ttl.get("PARAMETRIC_DYNAMIC", 1800)),
            "baseline_ttl_immune_or_static": float(ttl.get("IMMUNE_OR_STATIC", 86400)),
            "policy_gate_min_confidence": self.policy_gate.min_confidence,
            "policy_gate_min_sample_size": self.policy_gate.min_sample_size,
            "router_min_confidence_threshold": self.defaults.router_min_confidence_threshold,
        }
    def planner_params(self) -> Dict[str, Any]:
        """planner 构造候选参数：新增预算旋钮只需在此追加一行，装配层按签名自适应绑定"""
        return {
            "max_probe_rounds": self.defaults.max_probe_rounds,
            "max_probe_obs_chars": self.defaults.max_probe_obs_chars,
            "max_context_bytes": self.worker.max_context_bytes,
        }

    def dispatcher_params(self) -> Dict[str, Any]:
        """DagTaskDispatcher 构造候选参数：新增预算旋钮只需在此追加一行"""
        return {
            "max_concurrency": self.defaults.max_concurrency,
            "max_replans": self.defaults.max_replans,
            "max_step_relays": self.defaults.max_step_relays,
        }