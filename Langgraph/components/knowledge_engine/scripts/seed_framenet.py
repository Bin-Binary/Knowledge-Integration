import argparse
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import List, Optional

WORKSPACE_MARKER = ".ke_workspace.json"

# FrameNet 原生关系名 -> 系统标准关系枚举映射
RELATION_MAP = {
    "Inheritance": "Inherits from",
    "Precedes": "Precedes",
    "Causative_of": "Is Causative of",
    "Using": "Uses",
}


def clean_xml_text(raw_text: str) -> str:
    """清理 FrameNet XML 定义中的 <ex> 例句块及内联标记"""
    if not raw_text:
        return ""
    text = re.sub(r"<ex>.*?</ex>", "", raw_text, flags=re.DOTALL)
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\s+", " ", text).strip()


def resolve_safe_archive_dir(workspace_dir: Path, archive_subpath: str) -> Path:
    """安全校验：确保工作空间已初始化，且归档路径严格位于工作空间下"""
    ws_root = workspace_dir.resolve()
    if not (ws_root / WORKSPACE_MARKER).exists():
        raise PermissionError(
            f"目录 '{ws_root}' 尚未初始化为合法工作空间（缺少 {WORKSPACE_MARKER}），请先运行 init_workspace.py"
        )

    target_dir = (ws_root / archive_subpath).resolve()
    if not target_dir.is_relative_to(ws_root) or target_dir == ws_root:
        raise ValueError(
            f"非法归档路径 '{archive_subpath}'：必须是指向工作空间 '{ws_root}' 内部的子目录（如 'frames'）"
        )

    target_dir.mkdir(parents=True, exist_ok=True)
    return target_dir


def parse_single_frame_xml(xml_file: Path, timestamp: float) -> Optional[dict]:
    """直接解析本地物理路径下的单个 FrameNet v1.7 Frame XML 文件"""
    tree = ET.parse(xml_file)
    root = tree.getroot()
    # 剥离 XML 命名空间以便通用解析
    ns_match = re.match(r"\{.*\}", root.tag)
    ns = ns_match.group(0) if ns_match else ""

    frame_name = root.attrib.get("name")
    if not frame_name:
        return None

    # 1. 提取 definition
    def_elem = root.find(f"{ns}definition")
    raw_def = "".join(def_elem.itertext()) if def_elem is not None else ""
    definition = clean_xml_text(raw_def)

    # 2. 提取 Core & Peripheral Frame Elements
    frame_elements = []
    for fe_elem in root.findall(f"{ns}FE"):
        core_type = fe_elem.attrib.get("coreType", "")
        if core_type not in ("Core", "Peripheral"):
            continue
        fe_def_elem = fe_elem.find(f"{ns}definition")
        fe_raw_def = "".join(fe_def_elem.itertext()) if fe_def_elem is not None else ""
        frame_elements.append({
            "name": fe_elem.attrib["name"],
            "definition": clean_xml_text(fe_raw_def),
            "is_core": (core_type == "Core"),
        })

    # 3. 提取绑定的 Lexical Units
    lex_units = sorted([
        lu_elem.attrib["name"]
        for lu_elem in root.findall(f"{ns}lexUnit")
        if "name" in lu_elem.attrib
    ])

    # 4. 提取核心框架间关系（仅记录当前帧作为子帧指向父帧的关系边）
    relations = []
    for rel_group in root.findall(f"{ns}frameRelation"):
        rel_type_raw = rel_group.attrib.get("type", "")
        if rel_type_raw not in RELATION_MAP:
            continue
        for rel_frame in rel_group.findall(f"{ns}relatedFrame"):
            target_name = (rel_frame.text or "").strip()
            if target_name and target_name != frame_name:
                relations.append({
                    "relation_type": RELATION_MAP[rel_type_raw],
                    "target_frame": target_name,
                })

    return {
        "frame_name": frame_name,
        "definition": definition,
        "status": "verified",
        "hit_count": 1,
        "last_seen_at": timestamp,
        "lex_units": lex_units,
        "frame_elements": frame_elements,
        "relations": relations,
    }


def seed_from_local_framenet(
    framenet_root: Path,
    workspace_dir: Path,
    archive_subpath: str = "frames",
    filter_frames: Optional[List[str]] = None,
) -> None:
    fn_dir = framenet_root.resolve()
    frame_xml_dir = fn_dir / "frame"
    if not frame_xml_dir.is_dir():
        raise FileNotFoundError(
            f"在指定路径 '{fn_dir}' 下未找到 'frame/' 子目录，请确认指向的是完整的 framenet_v17 物理根目录"
        )

    out_dir = resolve_safe_archive_dir(workspace_dir, archive_subpath)
    xml_files = sorted(frame_xml_dir.glob("*.xml"))

    if filter_frames:
        target_set = set(filter_frames)
        xml_files = [f for f in xml_files if f.stem in target_set]

    now = time.time()
    count = 0
    for xml_path in xml_files:
        payload = parse_single_frame_xml(xml_path, now)
        if not payload:
            continue
        out_file = out_dir / f"{payload['frame_name']}.json"
        out_file.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        count += 1

    print(f"[成功] 已从 '{fn_dir}' 解析并导出 {count} 个种子框架至: {out_dir}")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="seed_framenet",
        description="分支 D 冷启动工具：从本地 framenet_v17 物理路径解析并导入种子框架至工作空间",
    )
    parser.add_argument(
        "-s", "--source",
        type=Path,
        required=True,
        help="本地 framenet_v17 语料库的物理根目录路径 (需包含 frame/*.xml)",
    )
    parser.add_argument(
        "-w", "--workspace",
        type=Path,
        required=True,
        help="已初始化的目标工作空间根目录路径",
    )
    parser.add_argument(
        "-a", "--archive",
        type=str,
        default="frames",
        help="工作空间内的相对归档子目录路径 (默认: 'frames')",
    )
    parser.add_argument(
        "--frames",
        nargs="*",
        default=None,
        help="可选：仅导入指定的框架名称列表 (例如: --frames Certainty Deciding Creating)",
    )
    args = parser.parse_args()

    try:
        seed_from_local_framenet(
            framenet_root=args.source,
            workspace_dir=args.workspace,
            archive_subpath=args.archive,
            filter_frames=args.frames,
        )
    except (FileNotFoundError, PermissionError, ValueError) as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
