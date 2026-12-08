# /main.py
import os
import sys

# 必须在导入任何第三方库和业务模块之前执行：
# 为 Windows 主进程及后续 uvicorn 派生的所有 reload/worker 子进程注入 UTF-8，
# 避免使用 os.execv 导致 Windows .venv 启动器逃逸回全局 Python！
if sys.platform == "win32":
    os.environ["PYTHONUTF8"] = "1"
    os.environ["PYTHONIOENCODING"] = "utf-8"
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import uvicorn
from dotenv import load_dotenv
from config.system_config import AgentSystemConfig


def start_server() -> None:
    """生产级程序总启动入口：从统一配置中心读取网络参数并拉起服务"""
    load_dotenv()

    cfg_path = os.getenv("AGENT_CONFIG_PATH", "config/agent_settings.json")
    sys_cfg = AgentSystemConfig.load_from_json(cfg_path)
    srv = sys_cfg.server

    uvicorn.run(
        "api.server:app",
        host=srv.host,
        port=srv.port,
        workers=1 if srv.reload else srv.workers,
        reload=srv.reload,
        log_level=srv.log_level,
        log_config=None,  # 禁用 Uvicorn 默认日志配置覆盖，完全交由全局观测组件接管
        access_log=True,
    )


if __name__ == "__main__":
    start_server()
