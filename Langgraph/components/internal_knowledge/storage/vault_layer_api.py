# /components/internal_knowledge/storage/vault_layer_api.py
"""三层归档读写门面（mixin）：信息层 / 实例层 / 链接层 / 投影重建的对外 API。

本类只承载「委托 + 写锁 + 快照刷新」样板代码，不含业务逻辑；由 `FrameVaultStorage`
以 mixin 方式继承，避免单文件行数膨胀，同时保证所有写入口共享同一把写锁。
"""
from __future__ import annotations

from dataclasses import asdict
from typing import Any, Dict, List, Sequence

from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.schemas.instance import InstanceRecord
from components.internal_knowledge.schemas.lex_unit import LexUnitDefinition
from components.internal_knowledge.storage import (
    corpus_landing,
    instance_binder,
    instance_ingest,
    instance_vault,
    lex_unit_vault,
    vault_io,
    vault_projection,
)
from components.internal_knowledge.storage.information_archive import (
    information_path,
    load_informations,
    render_information,
    search_information_ids,
)


class VaultLayerAPI:
    """子类必须提供 `_layout: VaultLayout`、`_lock` 与可用的 `refresh()`"""

    _layout: vault_io.VaultLayout
    _lock: Any

    def refresh(self) -> None:
        """重建内存索引快照（子类覆盖，此处仅声明契约）"""
        raise NotImplementedError

    def save_informations(self, infos: Sequence[Information]) -> List[str]:
        """幂等写入 information/<info_id>.md，返回落盘路径列表"""
        paths: List[str] = []
        with self._lock:
            for info in infos:
                path = information_path(self._layout.information_dir, info.info_id)
                vault_io.write_atomic(path, render_information(info))
                paths.append(str(path))
        return paths

    def load_informations(self, info_ids: Sequence[str]) -> List[Information]:
        """按主键批量水合离散原文切片（只读，缺失项静默跳过）"""
        with self._lock:
            return load_informations(self._layout.information_dir, info_ids)

    def search_informations(self, query: str, top_k: int) -> List[str]:
        """原文切片关键词基线检索：返回命中的 info_id 列表"""
        with self._lock:
            return search_information_ids(self._layout.information_dir, query, top_k)

    def save_instances(
        self, source_info_id: str, records: Sequence[InstanceRecord]
    ) -> str:
        """整份原子重写实例文件（唯一逐字事实源），并同步刷新派生反向索引"""
        with self._lock:
            path = instance_vault.write_instances(
                self._layout, source_info_id, list(records)
            )
            instance_vault.refresh_anno_index(self._layout)
            self.refresh()
        return str(path)

    def load_instances(self, source_info_id: str) -> List[InstanceRecord]:
        """按文件主键水合实例逐字行（缺失返回空列表，不抛异常）"""
        with self._lock:
            return instance_vault.read_instances(self._layout, source_info_id)

    def list_instance_sources(self) -> List[str]:
        """枚举实例层文件名（即 source_info_id），按字典序稳定排序"""
        return instance_vault.iter_instance_ids(self._layout.instances_dir)

    def load_instance_lines(
        self, source_info_id: str, limit: int = 0
    ) -> List[InstanceRecord]:
        """按 source_info_id 水合实例逐字记录（limit>0 时只取前 N 条）"""
        records = instance_vault.read_instances(self._layout, source_info_id)
        return records[:limit] if limit > 0 else records

    def land_draft_instances(
        self,
        source_info_id: str,
        lines: Sequence[tuple[int, str]],
        *,
        merge: bool = True,
        weight: float = 1.0,
    ) -> int:
        """清洗后逐字行落盘为实例草稿（anno_id 确定性派生，merge 时幂等增量），返回新增条数"""
        with self._lock:
            _, added = instance_ingest.land_draft_instances(
                self._layout, source_info_id, lines, merge=merge, weight=weight
            )
            self.refresh()
        return added

    def land_distilled_instances(
        self,
        source_info_id: str,
        body: str,
        units: Sequence[Any],
        *,
        merge: bool = True,
    ) -> int:
        """蒸馏单元 + 清洗后语料正文 ➔ 实例草稿（逐字行从正文水合，模板只供调度）"""
        with self._lock:
            _, added = instance_ingest.land_distilled_instances(
                self._layout, source_info_id, body, units, merge=merge
            )
            self.refresh()
        return added

    def save_lex_unit(self, unit: LexUnitDefinition) -> str:
        """原子落盘词元文件（链接层派生投影），并同步刷新内存索引快照"""
        with self._lock:
            path = lex_unit_vault.write_lex_unit(self._layout, unit)
            self.refresh()
        return str(path)

    def load_lex_unit(self, lu_name: str) -> LexUnitDefinition | None:
        """按词元主键水合链接层文件（缺失或损坏返回 None）"""
        return lex_unit_vault.load_lex_unit(self._layout.lex_units_dir, lu_name)

    def list_lex_units(self) -> List[LexUnitDefinition]:
        """全量加载链接层（按文件名稳定排序）"""
        units, _ = lex_unit_vault.scan_lex_units(self._layout.lex_units_dir)
        return [units[name] for name in sorted(units)]

    def load_anno_index(self) -> Dict[str, Any]:
        """读取 `publish/anno_index.json` 反向索引（派生只读缓存，缺失返回空字典）"""
        return instance_vault.load_anno_index(self._layout)

    def rebuild_projections(self) -> vault_projection.ProjectionReport:
        """全量重建三层投影（场景层指针 / 链接层代表样本 / 反向索引），幂等可重复执行"""
        with self._lock:
            report = vault_projection.rebuild_projections(self._layout)
            self.refresh()
        return report

    def land_corpus(
        self,
        corpus_path: str,
        *,
        source_info_id: str = "",
        min_log_freq: int = 1,
        merge: bool = True,
    ) -> Dict[str, Any]:
        """清洗后语料文件 ➔ 蒸馏 ➔ 逐字落盘（阶段一），并返回建模调度清单"""
        with self._lock:
            report = corpus_landing.land_corpus(
                self._layout,
                corpus_path,
                source_info_id=source_info_id,
                min_log_freq=min_log_freq,
                merge=merge,
            )
            self.refresh()
        return report.to_dict()

    def land_lines(
        self, source_info_id: str, body: str, *, merge: bool = True
    ) -> Dict[str, Any]:
        """已就绪正文 ➔ 逐字行原样落盘实例层（不经蒸馏，行号按正文换行 1-based）"""
        with self._lock:
            path, added = instance_ingest.land_draft_instances(
                self._layout,
                source_info_id,
                instance_ingest.split_verbatim_lines(body),
                merge=merge,
            )
            self.refresh()
        return {
            "source_info_id": source_info_id,
            "path": str(path),
            "landed_records": added,
        }

    def backfill_instances(self) -> Dict[str, Any]:
        """按链接层路由表确定性回填草稿实例（阶段三），并同步刷新反向索引"""
        with self._lock:
            report = instance_binder.backfill_bindings(self._layout)
            self.refresh()
        return asdict(report)