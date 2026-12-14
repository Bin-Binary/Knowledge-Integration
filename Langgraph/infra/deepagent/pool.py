# infra/deepagent/pool.py
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from langgraph.checkpoint.base import BaseCheckpointSaver

from infra.backends.permissions import PathAccessRule
from infra.deepagent.runner import DeepAgentWorkerRunner
from infra.deepagent.spec import DeepWorkerSpec
from infra.registry_exception_mapper import RegistryExceptionMapper
from infra.sanitization_pipeline import InputSanitizationPipeline
from protocols.integration import SkillCatalogProtocol, ToolRegistryProtocol
from schemas import AgentResponse, RouteContext

logger = logging.getLogger(__name__)

_DEFAULT_WORKERS_CONFIG = Path(__file__).resolve().with_name("default_workers.json")


@dataclass(frozen=True)
class PooledWorkerEntry:
    """池内通用子代理完整条目（含规格元数据与运行时 Runner）"""

    spec: DeepWorkerSpec
    runner: DeepAgentWorkerRunner
    description: str
    plannable: bool = True
    default_llm_role: str = "executor"


class DeepAgentPool:
    """
    基础设施层通用 DeepAgent 子代理池：
    - 统一从 infra 配置文件加载通用基础能力（只读探索、文件落盘等）；
    - 提供池级并发信号量限流、后台预热编译、按名称受控执行；
    - 供上层 AgentRegistry 桥接注册为同级无状态执行器。
    """

    def __init__(self, *, max_pool_concurrency: int = 8) -> None:
        self._entries: Dict[str, PooledWorkerEntry] = {}
        self._semaphore = asyncio.Semaphore(max(1, max_pool_concurrency))

    @classmethod
    def from_config(
        cls,
        *,
        adapters: Dict[str, Any],
        tool_registry: Optional[ToolRegistryProtocol] = None,
        skill_catalog: Optional[SkillCatalogProtocol] = None,
        exception_mapper: Optional[RegistryExceptionMapper] = None,
        sanitizer: Optional[InputSanitizationPipeline] = None,
        checkpointer: Optional[BaseCheckpointSaver[Any]] = None,
        workspace_root: Optional[str] = None,
        config_path: Path = _DEFAULT_WORKERS_CONFIG,
        overrides: Optional[Dict[str, Dict[str, Any]]] = None,
        base_overrides: Optional[Dict[str, Any]] = None,
        max_pool_concurrency: int = 8,
    ) -> DeepAgentPool:
        """从 infra 配置文件加载并初始化通用基础子代理池"""
        pool = cls(max_pool_concurrency=max_pool_concurrency)
        if not config_path.is_file():
            logger.warning("[DeepAgentPool] 未找到通用子代理配置文件: %s", config_path)
            return pool

        raw_text = config_path.read_text(encoding="utf-8-sig").strip()
        if not raw_text:
            logger.warning("[DeepAgentPool] 通用子代理配置文件为空，跳过加载: %s", config_path)
            return pool

        try:
            payload = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"通用子代理配置文件 JSON 解析失败 ({config_path}): {exc}") from exc

        raw_workers = payload.get("workers") if isinstance(payload, dict) else payload
        if not isinstance(raw_workers, list):
            raise ValueError(f"通用子代理配置文件格式错误: {config_path}")

        spec_fields = set(DeepWorkerSpec.model_fields.keys())
        pool_meta_fields = {"enabled", "description", "plannable", "default_llm_role"}
        allowed_json_keys = spec_fields | pool_meta_fields

        for item in raw_workers:
            if not isinstance(item, dict) or not item.get("enabled", True):
                continue

            unknown_keys = set(item.keys()) - allowed_json_keys
            if unknown_keys:
                raise ValueError(
                    f"Worker '{item.get('worker_name')}' 配置包含未定义的字段 {sorted(unknown_keys)}，"
                    f"请与 DeepWorkerSpec 对齐！"
                )

            worker_name = str(item["worker_name"]).strip()
            spec_kwargs: Dict[str, Any] = {k: v for k, v in item.items() if k in spec_fields}
            for tuple_key in ("allowed_roots", "skills_dirs", "internal_subagents"):
                if isinstance(spec_kwargs.get(tuple_key), list):
                    spec_kwargs[tuple_key] = tuple(spec_kwargs[tuple_key])

            if isinstance(spec_kwargs.get("extra_path_rules"), list):
                spec_kwargs["extra_path_rules"] = tuple(
                    r if isinstance(r, PathAccessRule) else PathAccessRule.model_validate(r)
                    for r in spec_kwargs["extra_path_rules"]
                )

            if workspace_root and not spec_kwargs.get("workspace_root"):
                spec_kwargs["workspace_root"] = workspace_root

            for key, value in (base_overrides or {}).items():
                if key in spec_fields and key != "worker_name":
                    spec_kwargs[key] = value

            worker_override = (overrides or {}).get(worker_name)
            if isinstance(worker_override, dict):
                for k, v in worker_override.items():
                    if k in spec_fields and k != "worker_name":
                        spec_kwargs[k] = v

            spec = DeepWorkerSpec.model_validate(spec_kwargs)
            llm_role = str(item.get("default_llm_role") or "executor")
            llm_client = adapters.get(llm_role, adapters["executor"])

            runner = DeepAgentWorkerRunner(
                spec,
                llm_client=llm_client,
                tool_registry=tool_registry,
                skill_catalog=skill_catalog,
                exception_mapper=exception_mapper,
                sanitizer=sanitizer,
                checkpointer=checkpointer,
            )
            pool.register(
                PooledWorkerEntry(
                    spec=spec,
                    runner=runner,
                    description=str(item.get("description") or worker_name),
                    plannable=bool(item.get("plannable", True)),
                    default_llm_role=llm_role,
                )
            )

        logger.info("[DeepAgentPool] 已加载 %d 个通用基础子代理: %s", len(pool._entries), pool.list_worker_names())
        return pool

    def register(self, entry: PooledWorkerEntry) -> None:
        self._entries[entry.spec.worker_name] = entry

    def get_entry(self, worker_name: str) -> PooledWorkerEntry:
        if worker_name not in self._entries:
            raise KeyError(f"通用子代理 '{worker_name}' 未注册，当前可用: {list(self._entries.keys())}")
        return self._entries[worker_name]

    def all_entries(self) -> List[PooledWorkerEntry]:
        return list(self._entries.values())

    def list_worker_names(self) -> List[str]:
        return list(self._entries.keys())

    async def execute(
        self,
        worker_name: str,
        context: RouteContext,
        *,
        extra_system_blocks: Sequence[str] = (),
        thread_id: Optional[str] = None,
    ) -> AgentResponse:
        entry = self.get_entry(worker_name)
        async with self._semaphore:
            return await entry.runner.run(
                context,
                extra_system_blocks=extra_system_blocks,
                thread_id=thread_id,
            )

    async def warmup(self, worker_names: Optional[Sequence[str]] = None) -> None:
        targets = (
            [self.get_entry(n).runner for n in worker_names]
            if worker_names is not None
            else [e.runner for e in self._entries.values()]
        )
        if targets:
            await asyncio.gather(*(r.ensure_compiled() for r in targets))
