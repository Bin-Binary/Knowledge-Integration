# /config/budget_key_config.py
"""预算层级键的配置载体（D12 / D13）。

职责单一：只负责"任务类型白名单"与"复杂度派生策略"两份纯数据的加载与校验，
不承载任何派生算法；算法落在 infra/budget/keys.py，供 planner / dispatcher / RAG 共用。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TaskTypeEntry(BaseModel):
    """单个任务类型的元数据（值域封闭，键不漂移）"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    description: str = Field(default="", description="该任务类型的中文释义")
    refine_by_worker_sig: bool = Field(
        default=False, description="相位 2 是否追加 worker_sig 细分（仅高基数复杂任务开启）"
    )


class TaskTypeCatalog(BaseModel):
    """任务类型白名单（D12）：类型宽松（新增只改 json）、值域封闭（运行时校验）"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: str = Field(default="1.0", min_length=1, description="目录版本")
    unknown_key: str = Field(default="__unknown__", min_length=1, description="未注册值的归并键")
    types: Dict[str, TaskTypeEntry] = Field(..., description="白名单条目：归一化任务类型 -> 元数据")

    @model_validator(mode="after")
    def _validate_catalog(self) -> "TaskTypeCatalog":
        if not self.types:
            raise ValueError("task_type_catalog.types 不能为空")
        if self.unknown_key in self.types:
            raise ValueError(
                f"unknown_key '{self.unknown_key}' 不能同时出现在 types 白名单中"
            )
        for task_type in self.types:
            if "/" in task_type:
                raise ValueError(
                    f"task_type '{task_type}' 不能包含分隔符 '/'（细键由派生函数拼接）"
                )
        return self

    def is_registered(self, task_type: str) -> bool:
        return task_type in self.types

    def refine_by_worker_sig(self, task_type: str) -> bool:
        entry = self.types.get(task_type)
        return bool(entry and entry.refine_by_worker_sig)


class TierRule(BaseModel):
    """单档位规则：`upto` 为覆盖上界（含），None 表示无上界"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    upto: Optional[int] = Field(default=None, ge=1, description="该档覆盖上界（含），null 表示无上界")
    score: int = Field(..., ge=0, description="落入该档时累计的分值")


class TieredDimension(BaseModel):
    """一维打分档位表（步数 / 依赖深度 / 执行器种类共用同一结构，新增维度零改代码）"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tiers: List[TierRule] = Field(..., min_length=1, description="严格递增的档位序列")

    @model_validator(mode="after")
    def _validate_tiers(self) -> "TieredDimension":
        bounds = [tier.upto for tier in self.tiers]
        tail_unbounded = bounds[-1] is None
        bounded = bounds[:-1] if tail_unbounded else bounds
        if any(bound is None for bound in bounded):
            raise ValueError("tiers 只允许最后一档为无上界（upto=null）")
        if any(left >= right for left, right in zip(bounded, bounded[1:])):
            raise ValueError("tiers 的 upto 必须严格递增")
        return self

    def score_for(self, value: int) -> int:
        for tier in self.tiers:
            if tier.upto is None or value <= tier.upto:
                return tier.score
        return self.tiers[-1].score


class WriteStepRule(BaseModel):
    """落盘步骤加分规则（含 workspace_builder 的执行计划视为高成本）"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    score: int = Field(default=1, ge=0, description="计划含落盘步骤时的加分")


class LevelThresholds(BaseModel):
    """累计分值到复杂度档位的阈值（高 / 中，其余为低）"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    high: int = Field(default=4, ge=1, description="累计分值 >= high 判为 high")
    medium: int = Field(default=2, ge=0, description="累计分值 >= medium 判为 medium")

    @model_validator(mode="after")
    def _validate_thresholds(self) -> "LevelThresholds":
        if self.high <= self.medium:
            raise ValueError("level_thresholds.high 必须大于 medium")
        return self


class ComplexityPolicy(BaseModel):
    """复杂度派生策略（D13）：四维打分 + 阈值，全部配置化，避免再次硬编码"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: str = Field(default="1.0", min_length=1, description="策略版本")
    step_count: TieredDimension = Field(..., description="步数档")
    dependency_depth: TieredDimension = Field(..., description="依赖深度档")
    worker_count: TieredDimension = Field(..., description="执行器种类档")
    write_step: WriteStepRule = Field(default_factory=WriteStepRule)
    level_thresholds: LevelThresholds = Field(default_factory=LevelThresholds)


def _load_json(path: str | Path) -> Dict[str, object]:
    file = Path(path)
    if not file.exists():
        raise FileNotFoundError(f"预算键配置文件不存在: {file.resolve()}")
    return json.loads(file.read_text(encoding="utf-8"))


def load_task_type_catalog(path: str | Path) -> TaskTypeCatalog:
    """加载并校验任务类型白名单（非法条目启动期即失败）"""
    return TaskTypeCatalog.model_validate(_load_json(path))


def load_complexity_policy(path: str | Path) -> ComplexityPolicy:
    """加载并校验复杂度派生策略（非法档位启动期即失败）"""
    return ComplexityPolicy.model_validate(_load_json(path))