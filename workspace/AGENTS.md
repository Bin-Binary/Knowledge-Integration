# WORKSPACE ENVIRONMENT CONTRACT (AGENTS.md)

## 1. 虚拟路径映射铁律（最高优先级）
- 当前工作空间物理根目录：`{{WORKSPACE_ROOT}}`（操作系统：`{{OS_NAME}}`）
- 物理根目录已 1:1 映射为虚拟根路径 `/`：
  - 调用所有原生文件工具（`ls`、`glob`、`read_file`、`grep`、`write_file`、`edit_file`）时，**必须直接以 `/` 开头**（例如 `/knowledge_vault/...` 或 `/sources/...`）。
  - **绝对禁止**在路径前额外添加 `workspace/`、`/workspace/` 或物理盘符（如 `D:/...`）。
  - 调用 `execute` 运行外部命令行（`node` / `python`）时，当前工作目录（CWD）已经是工作空间根目录，直接使用无前导斜杠的相对路径（如 `code-kb`）。

## 2. 工具调用与搜索防呆规范
- **【Windows 环境铁律】** 当前宿主为 Windows（`cmd.exe`），调用 `execute` 时**严禁使用 `ls`、`find`、`wc`、`sed`、`rm -rf` 或 Bash `<<EOF` Here-Doc 语法**；文件查找与全文搜索一律使用原生 `glob` / `grep` 工具，多行脚本优先用 `write_file` 落盘后再执行；
- **`grep` 精准子目录字面量检索**：内置 `grep` 为纯字面量匹配（不支持 `|` 正则），且**必须指定具体子目录 `path`**（如 `/sources/infra`），严禁对根目录 `/` 执行全盘 `grep`；检索多个关键词时，请在**同一轮响应中并发调用多个独立的 `grep` 工具**；
- **同轮并发读写**：读取或写入多个文件时，必须在**同一轮响应中并发调用多个 `read_file` / `write_file` / `edit_file`**，严禁逐个文件串行挤牙膏。

## 3. 同构工作记忆引用规范（Pass-by-Reference）
- **按引用优先水合**：若任务指令中包含 `[MemoryRef: info_xxx]` 句柄，首轮立即调用 `memory__read_refs` 加载 100% 无损原文，严禁重复扫描原文件；
- **大块调研主动落盘**：单次提炼的源码明细或规则清单超过 500 字时，优先调用 `memory__store_note` 存入会话工作记忆，并在最终回复中附带 `[MemoryRef: info_xxx]` 句柄与精炼摘要。
