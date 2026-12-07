# WORKSPACE ENVIRONMENT CONTRACT (AGENTS.md)

## 1. 虚拟路径映射铁律（最高优先级）
- 当前工作空间物理根目录：`{{WORKSPACE_ROOT}}`（操作系统：`{{OS_NAME}}`）
- 物理根目录已 1:1 映射为虚拟根路径 `/`：
  - 调用所有原生文件工具（`ls`、`glob`、`read_file`、`grep`、`write_file`、`edit_file`）时，**必须直接以 `/` 开头**（例如 `/ds-build/knowledge_vault/...` 或 `/temp_repos/...`）。
  - **绝对禁止**在路径前额外添加 `workspace/`、`/workspace/` 或物理盘符（如 `D:/...`），否则会生成双层 `workspace/workspace` 错误目录！
  - 调用 `execute` 运行外部命令行（`node` / `python`）时，当前工作目录（CWD）已经是工作空间根目录，直接使用无前导斜杠的相对路径（如 `ds-build/code-kb`）。

## 2. 高并发低耗时执行规范
- 优先使用原生工具与 `git__*` 专用工具，严禁通过 `execute` 拼接长命令读写文件；
- 读取多个文件时，必须在**单轮响应中并发调用多个 `read_file`**；
- 写入多个文件时，必须在**单轮响应中并发调用多个 `write_file`**，严禁逐个文件串行挤牙膏；
- 子智能体（Subagent）执行完任务后，仅向主智能体返回**已落盘文件路径清单 + 100字以内精炼摘要**，严禁重复粘贴长文内容。
