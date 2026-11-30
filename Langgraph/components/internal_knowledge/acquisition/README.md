# 知识采集环节

## 1. 架构总览

采集环节负责将外部数据源（本地文件、代码仓库、网页等）读取并切片为原子 `Information`，
是知识管线的第 2 阶段。采用**三层注册式架构**，变更频率由低到高分层，每层可独立扩展。

```
┌─────────────────────────────────────────────────────────────────┐
│  Layer 1  CompositeKnowledgeAcquirer   协议级路由调度器           │
│           路由表 Dict[(SourceScheme, suffix), Handler]            │
│           并发控制 / 单源超时 / 异常隔离 / 缺口路由兜底            │
│           变更频率：极低（新增 SourceScheme 才动）                 │
├─────────────────────────────────────────────────────────────────┤
│  Layer 2  AcquisitionPluginRegistry    源类型处理器注册中心        │
│           @register(name, routes=[(scheme, suffix)])  装饰器      │
│           discover() 自发现 + 按构造签名依赖注入实例化             │
│           变更频率：低（新增语言/文件类型才建 handler）            │
├─────────────────────────────────────────────────────────────────┤
│  Layer 3  <Lang>SliceStrategyRegistry  切片子策略注册中心          │
│           @register("strategy_name")  装饰器                      │
│           纯函数 (tree, lines, rel_path) -> List[RawChunk]        │
│           变更频率：高（业务演进常调保留策略）                     │
└─────────────────────────────────────────────────────────────────┘
```

三层注册机制与 `OrganizationPluginRegistry` 完全同构，零额外心智成本。

## 2. 目录结构

```
acquisition/
├── __init__.py
├── README.md                          ← 本文件
├── composite_acquirer.py              ← Layer 1：组合调度器
├── registry.py                        ← Layer 2：处理器注册中心
├── workspace_gap_router.py            ← 缺口路由器（LLM 驱动的数据源自动定位）
└── handlers/                          ← Layer 2/3：源类型处理器
    ├── __init__.py                    ← pkgutil 自发现扫描（触发 @register）
    ├── generic_text_handler.py        ← 通用文本兜底 (FILE/REPO, "*")
    ├── shell_script_handler.py        ← Shell 脚本 (FILE/REPO, ".sh"/".bash"/".zsh")
    ├── python_source_handler.py       ← Python 源码入口 (FILE/REPO, ".py")
    └── py_slice_strategies/           ← Layer 3：Python 子策略包（规划中）
        ├── __init__.py                ← 自发现扫描（触发 @register）
        ├── business_logic.py          ← 业务逻辑策略
        ├── exception_boundary.py      ← 异常边界策略
        └── data_model.py             ← 数据模型与全局配置策略
```

## 3. 各层职责与契约

### 3.1 Layer 1 — CompositeKnowledgeAcquirer

| 职责 | 说明 |
|------|------|
| 路由分发 | 按 `(SourceScheme, suffix)` 复合键查找 handler；精确后缀优先，`(scheme, "*")` 兜底 |
| 并发控制 | `asyncio.Semaphore` 限流，`handler_timeout_seconds` 单源超时 |
| 异常隔离 | 单源失败不阻断全局；全部失败才抛 `KnowledgePipelineError` |
| 缺口路由 | 未显式指定 `source_locators` 时，委托 `GapRoutingProtocol` 自动定位 |
| 不可变合并 | 采集结果幂等合并写回 `PipelineEnvelope.raw_infos` |

**不在此层做的事**：不关心文件内容语义、不做 AST 解析、不决定切什么。

### 3.2 Layer 2 — 源类型处理器（handlers/*.py）

每个处理器占住一组路由键，实现 `SourceHandlerProtocol.fetch_and_slice`：

```python
async def fetch_and_slice(
    self, uri: SourceURI, envelope: PipelineEnvelope
) -> List[Information]: ...
```

| 职责 | 说明 |
|------|------|
| 路由占位 | `@AcquisitionPluginRegistry.register(name, routes=[(scheme, suffix)])` |
| I/O 读取 | 异步读取文件内容（`asyncio.to_thread`） |
| 语法解析 | 按语言特性解析（AST / 正则 / 行扫描） |
| 策略调度 | 调用子策略注册表筛选高价值节点（若该语言有子策略层） |
| 统一后处理 | 窗口切片 `apply_window_bounds` / 上下文前缀注入 / `info_id` 生成 |
| 安全校验 | `resolve_local_uri_path` 防目录穿越 |

### 3.3 Layer 3 — 切片子策略（`<lang>_slice_strategies/`）

纯函数，只负责"从 AST 挑哪些节点"，返回 `List[RawChunk]`：

```python
RawChunk = Tuple[anchor_name: str, start_line: int, end_line: int, text: str]

# 子策略函数签名
def strategy_fn(
    tree: ast.Module,
    lines: List[str],
    rel_path: str,
) -> List[RawChunk]: ...
```

| 职责边界 | 子策略做 | 子策略不做 |
|----------|---------|-----------|
| AST 节点筛选 | 是 | — |
| 上下文前缀注入 | — | 否（入口统一做） |
| 窗口滑动切片 | — | 否（入口统一做） |
| info_id 生成 | — | 否（入口统一做） |
| 文件 I/O | — | 否（入口统一做） |

**设计约束**：子策略保持极简（30-50 行），所有后处理收敛到入口，避免策略间重复逻辑。

## 4. 扩展指南

### 4.1 新增语言处理器

1. 在 `handlers/` 下新建 `<lang>_handler.py`
2. 用装饰器声明路由：

```python
@AcquisitionPluginRegistry.register(
    "java_source",
    routes=[(SourceScheme.FILE, ".java"), (SourceScheme.REPO, ".java")],
)
class JavaSourceHandler:
    async def fetch_and_slice(self, uri, envelope) -> List[Information]: ...
```

3. **无需手动 import** — `handlers/__init__.py` 的 `pkgutil.iter_modules` 自动扫描发现
4. 若该语言需要子策略层，在 `handlers/` 下建 `<lang>_slice_strategies/` 包，入口内部嵌套私有注册表

### 4.2 新增切片子策略（以 Python 为例）

1. 在 `py_slice_strategies/` 下新建 `xxx.py`
2. 用装饰器注册纯函数：

```python
@PySliceStrategyRegistry.register("xxx")
def extract_xxx(
    tree: ast.Module, lines: List[str], rel_path: str
) -> List[RawChunk]: ...
```

3. **无需手动 import** — `py_slice_strategies/__init__.py` 自动扫描发现
4. 入口 `PythonSourceHandler` 默认启用全部策略；可通过 `enabled_strategies` 参数按名挑选

### 4.3 新增 SourceScheme

1. 在 `schemas/source_uri.py` 的 `SourceScheme` 枚举新增成员
2. 在 `composite_acquirer.py` 的路由表中注册对应 handler
3. 在 `workspace_gap_router.py` 的 `DEFAULT_ALLOWED_EXTS` 中补充可路由的扩展名

## 5. 联动注意事项

### 5.1 路由键唯一性

- `(SourceScheme, suffix)` 复合键**全局唯一**，后注册覆盖先注册
- 一个语言处理器应占住自己的路由键组（如 `.py` 归 `python_source`）
- 通配符 `"*"` 是协议级兜底，**每个 scheme 最多一个**；`generic_text_handler` 已占住 `(FILE, "*")` 和 `(REPO, "*")`
- 精确后缀优先于通配符匹配（`composite_acquirer.py:68` `_resolve_handler` 两级查找）

### 5.2 与评估层的职责边界

| 决策 | 归属层 | 原因 |
|------|--------|------|
| 切哪些 AST 节点 | 采集层（子策略） | 需访问完整 AST 结构 |
| 切片携带什么上下文 | 采集层（入口后处理） | 切片构造时注入 |
| 切片质量打分/丢弃 | 评估层（organization/heuristics） | 对成型 Information 评分 |

**关键约定**：保留策略调整**优先在采集层做**，评估层 `code_rules.py` 保持通用正则快筛。
采集层产出的结构化代码块天然会被 `heuristic_code_and_file` 高分直通（0.85），
无需为每种语言在评估层加专用规则。

### 5.3 依赖注入约定

`AcquisitionPluginRegistry.build_acquirer`（`registry.py:99`）按构造函数签名
从 `shared_deps` 字典自动匹配注入。处理器构造参数命名应与 `shared_deps` 的 key 对齐：

```python
# 约定 common key：workspace_root, min_chunk_chars, max_chars, overlap_chars
class PythonSourceHandler:
    def __init__(
        self,
        workspace_root: str | Path = ".",
        enabled_strategies: Optional[Sequence[str]] = None,  # 子策略层专属
        ...
    ): ...
```

`Optional` 参数默认 `None` 表示全启用 / 不启用，确保默认行为向后兼容。

### 5.4 安全约束

- 所有本地路径解析必须经过 `resolve_local_uri_path`（`utils.py:69`）
- 默认 `enforce_workspace_jail=True`，禁止访问工作区根目录之外的路径
- `UnicodeDecodeError` / `SyntaxError` 应静默返回空列表，不阻断管线

### 5.5 自发现扫描边界

| 扫描器 | 位置 | 扫描范围 | 不会扫描 |
|--------|------|----------|----------|
| `handlers/__init__.py` | `pkgutil.iter_modules` | `handlers/` 直接子模块 | 子目录（如 `py_slice_strategies/`） |
| `py_slice_strategies/__init__.py` | `pkgutil.iter_modules` | `py_slice_strategies/` 直接子模块 | 更深层嵌套 |
| `AcquisitionPluginRegistry.discover` | `pkgutil.walk_packages` | `acquisition` 包全树 | 已扫描过的包（幂等） |

`handlers/__init__.py` 用 `iter_modules`（非 `walk_packages`）扫描直接子模块，
**不会误扫** `py_slice_strategies/` 子包 — 子包有自己的 `__init__.py` 独立自发现。

### 5.6 缺口路由联动

`workspace_gap_router.py` 的 `DEFAULT_ALLOWED_EXTS` 决定了缺口路由能命中的文件类型。
新增语言处理器时，若希望该语言文件能被缺口路由自动发现，需同步在 `DEFAULT_ALLOWED_EXTS`
中补充对应扩展名。

## 6. 数据流概览

```
PipelineEnvelope.source_locators (显式指定)
        │
        ├─有─→ 解析为 SourceURI 列表
        │
        └─无─→ GapRoutingProtocol.route() 自动定位
                    │
                    ▼
            List[SourceURI]
                    │
                    ▼
    CompositeKnowledgeAcquirer.acquire()
        │  按 (scheme, suffix) 路由到 Handler
        │  信号量并发 + 单源超时
        ▼
    Handler.fetch_and_slice(uri, envelope)
        │  I/O 读取 → 语法解析 → 子策略筛选 → 后处理
        ▼
    List[Information]
        │  幂等合并写回
        ▼
    PipelineEnvelope.raw_infos (不可变更新)
```
