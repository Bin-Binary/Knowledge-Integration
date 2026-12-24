"""直接文本 / 文件双通道摄入：原始文本 -> 蒸馏单元 -> 实例层落盘。

设计要点：
1. `info_id` 由**正文内容哈希**派生（`info_<sha256[:16]>`），同一正文恒得同一主键，天然幂等去重；
   显式 `source_info_id` 优先，其次取 Frontmatter `info_id`，最后回落内容哈希。
2. **先蒸馏、再落实例层**：`instances/<source_info_id>.jsonl` 是唯一逐字事实源，
   每个 `DistilledUnit` 的 `line_no` 都能回到该正文取逐字行（模板文本绝不入实例层）。
3. `line_no` 是**正文内 1-based 行号**（YAML Frontmatter 不计入），与 `split_frontmatter`
   剥离 Frontmatter 后返回 body 的语义严格一致。
4. `information/` 目录不再由本模块写入；`information_dir` 仅作为 legacy 别名保留（取其父目录为库根）。
"""
from __future__ import annotations

import hashlib
import json
import re
import warnings
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

import yaml

from .models import DistilledUnit

if TYPE_CHECKING:
    from .router import MultiSourceCorpusDistiller

FRONTMATTER_DELIMITER = "---"
INFORMATION_FILE_SUFFIX = ".md"
INFO_ID_PREFIX = "info_"
INFO_ID_HEX_LEN = 16

_UNSAFE_FILENAME_RE = re.compile(r'[\\/:*?"<>|]')
_LOG_LINE_RE = re.compile(
    r"^(?:\[\s*[A-Z]+\s*\]"
    r"|\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}"
    r"|\d{2}:\d{2}:\d{2}"
    r"|[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})"
)
_PY_STMT_RE = re.compile(r"^(?:def |class |import |from |async def |@|\s{4,})", re.MULTILINE)
_MD_SIGNAL_RE = re.compile(r"^(?:#{1,6}\s|>\s|- \s|\*\s|\d+\.\s|```)", re.MULTILINE)


def split_frontmatter(text: str) -> Tuple[Dict[str, Any], str]:
    """剥离 YAML Frontmatter，返回 (元数据, 正文)；无合法 Frontmatter 时元数据为空"""
    if not text.startswith(FRONTMATTER_DELIMITER + "\n"):
        return {}, text
    parts = text.split(FRONTMATTER_DELIMITER, 2)
    if len(parts) < 3:
        return {}, text
    try:
        meta = yaml.safe_load(parts[1]) or {}
    except yaml.YAMLError:
        return {}, text
    if not isinstance(meta, dict) or not meta:
        return {}, text
    return meta, parts[2].lstrip("\r\n")


def make_info_id(body: str) -> str:
    """由正文内容派生确定性主键（info_<sha256[:16]>），同正文恒同主键"""
    digest = hashlib.sha256(body.strip().encode("utf-8")).hexdigest()[:INFO_ID_HEX_LEN]
    return f"{INFO_ID_PREFIX}{digest}"


def information_filename(info_id: str) -> str:
    """主键 -> 跨平台安全文件名"""
    return f"{_UNSAFE_FILENAME_RE.sub('_', info_id)}{INFORMATION_FILE_SUFFIX}"


def information_path(directory: Path, info_id: str) -> Path:
    return Path(directory) / information_filename(info_id)


def render_information(
    info_id: str,
    body: str,
    *,
    source: str,
    topic: Optional[str] = None,
) -> str:
    """渲染信息层文件（YAML Frontmatter: info_id/topic/source + 逐字正文）"""
    frontmatter: Dict[str, Any] = {"info_id": info_id, "source": source}
    if topic:
        frontmatter["topic"] = topic
    header = yaml.safe_dump(frontmatter, allow_unicode=True, sort_keys=False).strip()
    return f"{FRONTMATTER_DELIMITER}\n{header}\n{FRONTMATTER_DELIMITER}\n\n{body}\n"


def materialize_information(
    body: str,
    information_dir: Path,
    *,
    source: str,
    topic: Optional[str] = None,
    overwrite: bool = False,
) -> Tuple[str, Path]:
    """legacy 迁移工具：把原始文本落盘为 information/<info_id>.md（已存在则复用），返回 (info_id, 路径）

    仅供存量信息层迁移 / 历史产物复核使用；**新写入一律走实例层**
    （`instance_ingest.land_distilled_instances` 或 `corpus_landing.land_body`）。
    """
    info_id = make_info_id(body)
    path = information_path(information_dir, info_id)
    if overwrite or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            render_information(info_id, body, source=source, topic=topic),
            encoding="utf-8",
        )
    return info_id, path


def detect_suffix(text: str, *, default: str = ".md") -> str:
    """无文件后缀时按内容嗅探来源类别（.json / .py / .log / .md）"""
    sample = (text or "").strip()
    if not sample:
        return default

    if sample[0] in "{[":
        try:
            payload = json.loads(sample)
            if isinstance(payload, (dict, list)):
                return ".json"
        except (json.JSONDecodeError, ValueError):
            pass

    lines = [line for line in sample.splitlines() if line.strip()]
    if not lines:
        return default

    py_hits = len(_PY_STMT_RE.findall(sample))
    if py_hits >= 2 and py_hits >= len(lines) * 0.3:
        return ".py"

    log_hits = sum(1 for line in lines if _LOG_LINE_RE.match(line.strip()))
    if len(lines) >= 3 and log_hits >= max(2, int(len(lines) * 0.3)):
        return ".log"

    if _MD_SIGNAL_RE.search(sample):
        return ".md"
    return default


def _resolve_vault_root(
    vault_root: Optional[Path], information_dir: Optional[Path]
) -> Optional[Path]:
    """解析库根：`vault_root` 优先；`information_dir` 为 legacy 别名（仅取父目录，不再写 .md）"""
    if vault_root is not None:
        return Path(vault_root)
    if information_dir is not None:
        warnings.warn(
            "information_dir 已废弃：information/ 不再落盘，请改用 vault_root 落实例层",
            DeprecationWarning,
            stacklevel=3,
        )
        return Path(information_dir).parent
    return None


def _land_instances(
    root: Path, source_info_id: str, body: str, units: List[DistilledUnit]
) -> int:
    """蒸馏单元 ➔ `instances/<source_info_id>.jsonl`（惰性导入，避免蒸馏层反向依赖知识库）"""
    from components.internal_knowledge.storage import instance_ingest, vault_io

    layout = vault_io.VaultLayout(
        root=root,
        frames_dir=root / vault_io.FRAMES_DIR_NAME,
        information_dir=root / vault_io.INFORMATION_DIR_NAME,
        index_path=root / vault_io.FRAME_INDEX_FILENAME,
    )
    layout.ensure_dirs()
    _, added = instance_ingest.land_distilled_instances(layout, source_info_id, body, units)
    return added


def ingest_direct_text(
    distiller: "MultiSourceCorpusDistiller",
    raw_text: str,
    *,
    vault_root: Optional[Path] = None,
    information_dir: Optional[Path] = None,
    source: str = "inline:text",
    topic: Optional[str] = None,
    suffix: Optional[str] = None,
    min_log_freq: int = 1,
    source_info_id: str = "",
) -> List[DistilledUnit]:
    """直接文本摄入通道（无源文件场景：对话输出 / 工具 stdout / 粘贴片段）。

    流程：正文 -> 内容嗅探来源类别 -> 蒸馏 -> 实例层落盘（`vault_root` 给定时）。
    `source` / `topic` 为 legacy Frontmatter 参数，保留签名以兼容存量调用，不再参与落盘。
    """
    body = raw_text.strip()
    if not body:
        return []

    resolved_suffix = (suffix or detect_suffix(body)).lower()
    info_id = (source_info_id or "").strip() or make_info_id(body)
    units = distiller.distill_text(
        body,
        suffix=resolved_suffix,
        min_log_freq=min_log_freq,
        info_id=info_id,
    )
    root = _resolve_vault_root(vault_root, information_dir)
    if root is not None and units:
        _land_instances(root, info_id, body, units)
    return units


def ingest_file(
    distiller: "MultiSourceCorpusDistiller",
    path: Path,
    *,
    vault_root: Optional[Path] = None,
    information_dir: Optional[Path] = None,
    suffix: Optional[str] = None,
    min_log_freq: int = 1,
    source_info_id: str = "",
) -> List[DistilledUnit]:
    """文件摄入通道：剥离已有 Frontmatter 后蒸馏正文，并按需落实例层。

    主键优先级：`source_info_id` > Frontmatter `info_id` > 文件名去后缀（文件名即外键）。
    line_no 一律为正文内行号，与 ingest_direct_text 口径一致。
    """
    path = Path(path)
    raw_text = path.read_text(encoding="utf-8")
    meta, body = split_frontmatter(raw_text)
    body = body.strip()
    if not body:
        return []

    info_id = (
        (source_info_id or "").strip()
        or str(meta.get("info_id") or "")
        or path.stem
    )
    resolved_suffix = (suffix or path.suffix or detect_suffix(body)).lower()
    units = distiller.distill_text(
        body,
        suffix=resolved_suffix,
        min_log_freq=min_log_freq,
        info_id=info_id,
    )
    root = _resolve_vault_root(vault_root, information_dir)
    if root is not None and units:
        _land_instances(root, info_id, body, units)
    return units