# 同构记忆引擎运行时子包（`internal_knowledge/memory`）

## 1. 定位与核心设计

`internal_knowledge/memory` 是**同构记忆引擎（Isomorphic Memory Engine）**的运行期执行子包。它向上实现 `protocols.RuntimeMemoryProtocol`（供 `infra/tools/memory_tools.py` 调用，严守零反向依赖），向下直接复用 `LocalMarkdownStorage` 的四层抽象粒度与索引内核，实现**一库两用、双轨隔离**：

1. **轨道 A（在线工作记忆）**：按 `session_id` 隔离分配 `SessionVaultPool`（`data/runtime_memory/{session_id}/`），以纯磁盘 I/O 毫秒级直写 L1 `Information` 卡片（`<5ms`），向主智能体仅返回轻量引用句柄 `[MemoryRef: info_xxx]`，支持运行期快速检索与 100% 无损原文水合。
2. **轨道 B（异步候选沉淀）**：将通过真实执行验证的运行期切片打包进 `PipelineEnvelope`，后台异步触发全局知识库引擎的 `organization.organize()` ➔ `storage.save()`，零阻塞主链路并将高价值结晶落盘至全局 `debug/` 候选区。

---

## 2. 目录结构

```text
components/internal_knowledge/memory/
├── __init__.py          # 子包门面（触发 ops 自动发现并导出 IsomorphicMemoryRouter）
├── README.md            # 本文档：架构设计、调用链路与横向扩展指南
├── router.py            # MemoryOperationRegistry 注册中心 + IsomorphicMemoryRouter 极简门面
├── session_pool.py      # SessionVaultPool 线程安全会话级存储池（LRU 缓存与隔离回收）
└── ops/                 # 独立操作插件目录（新增操作直接加文件 + 装饰器注册）
    ├── __init__.py      # pkgutil 自动扫描发现插件
    ├── store_op.py      # store_note：毫秒级直写 L1 工作记忆卡片
    ├── search_read_op.py# search & read_refs：双轨同构检索与 100% 无损水合
    └── promote_op.py    # promote_to_wiki_candidate：后台异步四阶图谱提炼沉淀
```

---

## 3. 运行时数据流向

```text
[Agent 工具调用 (memory__store_note / memory__search / memory__read_refs)]
       │
       ▼
IsomorphicMemoryRouter (实现 protocols.RuntimeMemoryProtocol)
       │  MemoryOperationRegistry.dispatch(op_name, ctx, **kwargs)
       ├──▶ [store_note]  ➔ SessionVaultPool.get(sid) ➔ save_informations() (<5ms) ➔ 返回 [MemoryRef: info_xxx]
       ├──▶ [search]      ➔ retrieve(working + global) ➔ 返回命中 ID 与单行高密摘要
       ├──▶ [read_refs]   ➔ load_contents(ids) (优先会话池，未命中回退全局库) ➔ 返回 100% 原文
       └──▶ [promote]     ➔ asyncio.create_task(_bg_promote) ➔ organize() -> save() 至全局 debug/
```

---

## 4. 横向扩展指南：如何新增一个记忆操作？

得益于 `MemoryOperationRegistry` 的签名自适配分发机制（`inspect.signature`），新增操作（例如 `forget_note` 或 `list_working`）无需修改 `router.py`：

1. **在 `ops/` 下新建独立文件**（如 `ops/forget_op.py`）：
   ```python
   from components.internal_knowledge.memory.router import MemoryOpContext, MemoryOperationRegistry

   @MemoryOperationRegistry.register("forget_note")
   async def handle_forget_note(ctx: MemoryOpContext, session_id: str) -> str:
       ctx.pool.cleanup(session_id)
       return "✅ 当前会话瞬态工作记忆已清空。"
   ```
2. **重启即可生效**：`ops/__init__.py` 会在包导入时通过 `pkgutil.walk_packages` 自动扫描并注册该算子。

---

## 5. 快速装配示例

```python
from components.internal_knowledge.memory import (
    IsomorphicMemoryRouter,
    MemoryOpContext,
    SessionVaultPool,
)

pool = SessionVaultPool(runtime_root="./data/runtime_memory")
ctx = MemoryOpContext(
    pool=pool,
    global_storage=global_knowledge_engine.storage,
    global_engine=global_knowledge_engine,
)
runtime_memory = IsomorphicMemoryRouter(ctx)

# 注入至 AggregatedToolRegistry.build_from_catalog(runtime_memory=runtime_memory)
```
