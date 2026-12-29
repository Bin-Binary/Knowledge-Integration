import argparse
import json
import shutil
import sys
import time
from pathlib import Path

WORKSPACE_MARKER = ".ke_workspace.json"
DEFAULT_SUBDIRS = ("frames", "instances", "lexicon")


def init_workspace(workspace_dir: Path, force: bool = False) -> None:
    target = workspace_dir.resolve()
    marker_file = target / WORKSPACE_MARKER

    if marker_file.exists() and not force:
        print(f"[跳过] 工作空间已存在: {target} (如需重建请加 --force)", file=sys.stderr)
        sys.exit(1)

    if force and target.exists():
        shutil.rmtree(target)

    target.mkdir(parents=True, exist_ok=True)
    for sub in DEFAULT_SUBDIRS:
        (target / sub).mkdir(parents=True, exist_ok=True)

    # 初始化默认空词表，避免首次启动读取报错
    (target / "lexicon" / "mwes.json").write_text("{}", encoding="utf-8")
    (target / "lexicon" / "lus.json").write_text("{}", encoding="utf-8")

    # 写入工作空间合法性标记
    meta = {
        "schema_version": "1.0",
        "created_at": time.time(),
        "subdirs": list(DEFAULT_SUBDIRS),
    }
    marker_file.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"[成功] 已初始化知识引擎工作空间: {target}")
    for sub in DEFAULT_SUBDIRS:
        print(f"  ├─ 归档目录: {target / sub}")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="init_workspace",
        description="初始化 knowledge_engine 持久化工作空间与归档目录",
    )
    parser.add_argument(
        "-w", "--workspace",
        type=Path,
        required=True,
        help="目标工作空间根目录路径 (例如: ./data/workspace_01)",
    )
    parser.add_argument(
        "-f", "--force",
        action="store_true",
        help="若工作空间已存在，清空并强制重新初始化",
    )
    args = parser.parse_args()
    init_workspace(workspace_dir=args.workspace, force=args.force)


if __name__ == "__main__":
    main()
