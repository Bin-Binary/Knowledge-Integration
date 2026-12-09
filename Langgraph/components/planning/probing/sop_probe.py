# components/planning/probing/sop_probe.py
from __future__ import annotations

import logging
import re
from typing import List, Optional

from components.planning.probing.registry import GovernorProbeRegistry
from protocols import RuntimeMemoryProtocol
from protocols.integration import SkillCatalogProtocol

logger = logging.getLogger(__name__)

_HEADING_OR_STAGE_RE = re.compile(r"^(?:#{1,3}\s+.+|[-*]\s+\*\*.+|\d+\.\s+.+)$", re.MULTILINE)


@GovernorProbeRegistry.register("sop_skeleton_probe", priority=5)
class SopContextExplorer:
    """
    规划期 SOP 脉络勘探器（Skill 即 SOP）：
    - 仅在用户目标命中 SkillCatalog 元数据时，提取 SKILL.md 的阶段骨架与流转脉络；
    - 自动剥离冗长示例、模板正文与底层细节，避免规划器陷入细节泥潭；
    - 支持将完整 SKILL.md 旁路存入轨道一 WorkingMemoryEngine，供下游按需水合。
    """

    def __init__(
        self,
        skill_catalog: Optional[SkillCatalogProtocol] = None,
        runtime_memory: Optional[RuntimeMemoryProtocol] = None,
        planner_node_id: str = "local_sandbox_agent",
    ) -> None:
        self._catalog = skill_catalog
        self._memory = runtime_memory
        self._node_id = planner_node_id

    @staticmethod
    def _extract_sop_skeleton(raw_markdown: str, max_chars: int = 1200) -> str:
        """提取标题、阶段列表与核心步骤骨架，抛开大段代码/模板细节"""
        lines = _HEADING_OR_STAGE_RE.findall(raw_markdown)
        skeleton = "\n".join(lines).strip()
        return skeleton[:max_chars] if skeleton else raw_markdown[:max_chars]

    async def inspect_matched_sops(self, session_id: str, user_goal: str) -> str:
        """检索并提炼与当前目标相关的 Skill SOP 脉络（抛开细节）"""
        if self._catalog is None:
            return ""

        goal_lower = user_goal.lower()
        matched_blocks: List[str] = []

        for meta in self._catalog.list_skills_for_agent(self._node_id):
            if meta.name.lower() in goal_lower or any(
                kw in goal_lower for kw in meta.description.lower().split() if len(kw) >= 4
            ):
                try:
                    full_doc = self._catalog.get_skill_instruction(self._node_id, meta.name)
                    skeleton = self._extract_sop_skeleton(full_doc)
                    ref_note = ""
                    if self._memory is not None:
                        ref_handle = await self._memory.store_note(
                            session_id=session_id,
                            topic=f"sop_{meta.name}",
                            summary=f"技能 {meta.name} 完整 SOP 规程",
                            content=full_doc,
                        )
                        ref_note = f"（完整规程已外置: {ref_handle}）"
                    matched_blocks.append(f"### 命中 SOP 技能: `{meta.name}` {ref_note}\n{skeleton}")
                except Exception as exc:
                    logger.debug("[SopExplorer] 读取技能 '%s' 骨架跳过: %s", meta.name, exc)

        return "\n\n".join(matched_blocks)

    async def gather_initial_context(self, *, session_id: str, user_goal: str) -> str:
        """实现 GovernorProbeRegistry 前置上下文探测钩子"""
        return await self.inspect_matched_sops(session_id, user_goal)