"""物理归档布局：所有路径与命名断言的唯一出处。"""
import re
from pathlib import Path

FRAME_NAME_RE = re.compile(r"^[A-Z][a-zA-Z0-9_]*$")
SOURCE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_\-]{7,}$")
ANNOTATION_KEY_RE = re.compile(r"^[0-9a-f]{16}$")

DIRS = ("frames", "lex_units", "instances", "sources", "publish", ".snapshots", ".trash", "dlq")
FRAME_INDEX = "frame_index.json"
ANNO_INDEX = "anno_index.json"
TX_LEDGER = "tx_seq.json"


class VaultLayout:
    """路径解析器；init 负责一次性建目录。"""

    def __init__(self, root: Path, create: bool = False):
        self.root = Path(root)
        if create:
            for name in DIRS:
                (self.root / name).mkdir(parents=True, exist_ok=True)

    def frame(self, frame_name: str) -> Path:
        assert_frame_name(frame_name)
        return self.root / "frames" / f"{frame_name}.json"

    def lex_unit(self, lu: str) -> Path:
        return self.root / "lex_units" / f"{lu}.json"

    def batch(self, source_info_id: str) -> Path:
        assert_source_id(source_info_id)
        return self.root / "instances" / f"{source_info_id}.jsonl"

    def source_meta(self, source_info_id: str) -> Path:
        return self.root / "sources" / f"{source_info_id}.json"

    def dlq(self, source_info_id: str) -> Path:
        return self.root / "dlq" / f"{source_info_id}.jsonl"

    def snapshot(self, frame_name: str, tx_seq: int) -> Path:
        return self.root / ".snapshots" / f"{frame_name}.{tx_seq}.json"

    def trash_dir(self, tx_seq: int) -> Path:
        return self.root / ".trash" / str(tx_seq)

    def publish(self, name: str) -> Path:
        return self.root / "publish" / name

    def lock_file(self) -> Path:
        return self.root / ".lock"

    def frame_names(self) -> list[str]:
        return sorted(p.stem for p in (self.root / "frames").glob("*.json"))

    def batch_ids(self) -> list[str]:
        return sorted(p.stem for p in (self.root / "instances").glob("*.jsonl"))


def assert_frame_name(frame_name: str) -> None:
    if not FRAME_NAME_RE.match(frame_name):
        raise ValueError(f"非法 frame_name: {frame_name!r}")


def assert_source_id(source_info_id: str) -> None:
    if not SOURCE_ID_RE.match(source_info_id):
        raise ValueError(f"非法 source_info_id: {source_info_id!r}")


def assert_anno_id(anno_id: str) -> None:
    if not ANNOTATION_KEY_RE.match(anno_id):
        raise ValueError(f"非法 anno_id: {anno_id!r}")
