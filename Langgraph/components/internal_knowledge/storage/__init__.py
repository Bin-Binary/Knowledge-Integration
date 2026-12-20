# /components/internal_knowledge/storage/__init__.py
"""双层归档存储内核：新建/更新/删除/自愈四阶段事务 + 本地 framenet_v17 懒加载适配"""
from components.internal_knowledge.storage.frame_vault_storage import FrameVaultStorage
from components.internal_knowledge.storage.framenet_seeder import materialize_native_frame

__all__ = [
    "FrameVaultStorage",
    "materialize_native_frame",
]