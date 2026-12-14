# /infra/backends/verification.py
"""落盘声明核验（D1 轨道 B）：代码侧兜底核验，复用同一 WorkspacePathGuard。

职责单一：给定 guard 与 LLM 声明的路径清单，逐条走 guard 权限校验并确认文件是否存在，
把结果分成"可信 / 缺失 / 被权限拒绝"三类。不做 hash 校验，不写盘，不抛异常。
"""
from __future__ import annotations

import logging
from typing import List, Sequence

from pydantic import BaseModel, ConfigDict, Field

from infra.backends.permissions import WorkspacePathGuard

logger = logging.getLogger(__name__)


class VerificationResult(BaseModel):
    """核验结果值对象（不可变）：verified 是唯一可作为"已落盘"依据的字段"""

    model_config = ConfigDict(frozen=True)

    verified: List[str] = Field(default_factory=list)
    missing: List[str] = Field(default_factory=list)
    rejected_by_guard: List[str] = Field(default_factory=list)


def verify_claims(guard: WorkspacePathGuard, claims: Sequence[str]) -> VerificationResult:
    """逐条核验声明路径：guard 拒绝归入 rejected_by_guard，通过但不存在归入 missing"""
    verified: List[str] = []
    missing: List[str] = []
    rejected: List[str] = []

    for raw in claims or ():
        claim = str(raw or "").strip()
        if not claim:
            continue
        try:
            resolved = guard.resolve_and_validate(claim, operation="read")
        except PermissionError:
            rejected.append(claim)
            continue
        except Exception as exc:
            logger.warning("[Verify] 路径解析异常，按缺失处理: '%s' (%s)", claim, exc)
            missing.append(claim)
            continue

        if resolved.exists():
            rel = _relative_posix(resolved, guard)
            verified.append(rel)
        else:
            missing.append(claim)

    if rejected:
        logger.warning("[Verify] 有 %d 条声明被权限拒绝: %s", len(rejected), rejected)
    return VerificationResult(
        verified=verified,
        missing=missing,
        rejected_by_guard=rejected,
    )


def _relative_posix(resolved, guard: WorkspacePathGuard) -> str:
    """输出相对主工作区的 POSIX 路径，与 guard 的虚拟根语义保持一致"""
    try:
        return resolved.relative_to(guard.primary_root).as_posix()
    except ValueError:
        return str(resolved)


__all__ = ["VerificationResult", "verify_claims"]
