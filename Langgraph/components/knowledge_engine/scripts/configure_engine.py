import argparse
import json
import sys
from pathlib import Path

MODULE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MODULE_ROOT))

from config import DEFAULT_CONFIG_PATH, EngineConfig

WORKSPACE_MARKER = ".ke_workspace.json"

def run_configure(args: argparse.Namespace) -> None:
    config_path = Path(args.config).resolve()
    cfg = EngineConfig.load(config_path)

    if args.show:
        print(f"当前配置文件: {config_path}\n" + "-" * 50)
        print(json.dumps(cfg.model_dump(mode="json"), ensure_ascii=False, indent=2))
        return

    if args.workspace is not None:
        ws_root = Path(args.workspace).resolve()
        if not (ws_root / WORKSPACE_MARKER).exists():
            raise PermissionError(
                f"路径 '{ws_root}' 尚未初始化为合法工作空间（缺少 {WORKSPACE_MARKER}），请先执行 init_workspace.py"
            )
        cfg.storage.workspace_dir = str(ws_root)

    if args.spacy_model is not None:
        cfg.nlp.spacy_model = args.spacy_model
    if args.base_url is not None:
        cfg.llm.base_url = args.base_url
    if args.api_key_env is not None:
        cfg.llm.api_key_env = args.api_key_env
    if args.fast_model is not None:
        cfg.llm.fast_model = args.fast_model
    if args.reasoning_model is not None:
        cfg.llm.reasoning_model = args.reasoning_model
    if args.promotion_threshold is not None:
        cfg.lifecycle.promotion_threshold = args.promotion_threshold
    if args.zombie_ttl_days is not None:
        cfg.lifecycle.zombie_ttl_days = args.zombie_ttl_days
    if args.window_size is not None:
        cfg.lifecycle.context_window_size = args.window_size
    if args.enable_web_search is not None:
        cfg.llm.enable_web_search = args.enable_web_search

    cfg.save(config_path)
    print(f"[成功] 已一键写入配置至: {config_path}")

def main() -> None:
    parser = argparse.ArgumentParser(
        prog="configure_engine",
        description="一键配置或增量更新 knowledge_engine/config/default.json",
    )
    parser.add_argument("-c", "--config", type=Path, default=DEFAULT_CONFIG_PATH, help="目标配置文件路径")
    parser.add_argument("--show", action="store_true", help="查看当前配置内容")
    parser.add_argument("-w", "--workspace", type=Path, default=None, help="绑定已初始化的工作空间路径")
    parser.add_argument("--spacy-model", type=str, default=None, help="设置 spaCy 模型名")
    parser.add_argument("--base-url", type=str, default=None, help="设置 LLM 接口 Base URL")
    parser.add_argument("--api-key-env", type=str, default=None, help="设置 API Key 环境变量名")
    parser.add_argument("--fast-model", type=str, default=None, help="设置分支 A 消歧与抽取模型")
    parser.add_argument("--reasoning-model", type=str, default=None, help="设置分支 B/C 裂变建帧模型")
    parser.add_argument("--promotion-threshold", type=int, default=None, help="设置自动转正命中阈值")
    parser.add_argument("--zombie-ttl-days", type=int, default=None, help="设置僵尸条目淘汰天数")
    parser.add_argument("--window-size", type=int, default=None, help="设置前文指代滑窗句数")
    parser.add_argument(
        "--web-search",
        dest="enable_web_search",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="开启或关闭联网检索 (--web-search / --no-web-search)",
    )

    args = parser.parse_args()
    try:
        run_configure(args)
    except PermissionError as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
