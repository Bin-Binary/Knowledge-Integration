# /components/incident_triage/bridges/__init__.py
"""桥接层：incident_triage 与框架知识底座之间的协议适配器集合。"""
from .frame_vault_bridge import FrameVaultBridge, frame_name_of

__all__ = ["FrameVaultBridge", "frame_name_of"]