# 构建问题分类规范（领域本体与形式化约束 v2.0）
> **定位**：定义故障分类的领域本体（Domain Ontology）、一阶形式化约束（C1–C12）及双库演进准入契约。
> **演进入口**：所有新增 `problem_type` 与指纹正则统一经由 `corpora/10_inbox/debug/issues_categorize/` 进入评审晋升通道（周期 1 在线低置信兜底 → 周期 2 问题驱动实战校验 → 晋升 `release` → 合入 `corpora/20_wiki/`），底层分诊引擎保持彻底无状态。

---

## 一、 核心规则与形式化约束

### 1. 表征词元（Lexical Tokens）
* **`表征词元`备注 1**：表征词元分为两类：1. `高区分度表征`（指纹级特征正则，直接激活唯一 `problem_type`）；2. `低区分度表征`（通用级/多义现象正则，单点视为噪声，必须降权或用于组合）。
* **`表征词元`备注 2**：`低区分度表征`单点命中在路由中属于`噪声`；`低区分度表征`内部局部滑窗组合用于生成`共现表征`候选；`低区分度表征` + `高区分度表征`组合用于多规则累加填充 `Core` 字段。
* **`表征词元`备注 3**：`共现表征`仅在无任何`高区分度表征`命中时用于路由降级。

### 2. 路由与级联消歧规则
* **`路由`规则备注 1（直达）**：解析工具先经错误锚点滑动窗口切片，再双路匹配`高区分度表征`和`低区分度表征`；若仅命中单一 `problem_type` 的`高区分度表征`，直接锁定【根因】（`DIRECT_LOCKED`）；若命中复数 `problem_type`，触发级联消歧规则。
* **`路由`规则备注 2（降级路径）**：若全量回溯未命中任何`高区分度表征`（即窗口内仅存在`低区分度表征`），查询`附录.共现路由表`，在局部滑窗（`window_lines`）内执行组合匹配并跳转路由目标 `problem_type`（`COOCCURRENCE_FALLBACK`）。
* **`路由`规则备注 3（双生命周期自演进兜底）**：若既无`高区分度表征`，也无法通过`共现表征`消除歧义，则路由至 `UNKNOWN_NEEDS_AI`：
  * **周期 1（在线低置信兜底）**：AI 基于错误窗口切片提议追加正则或新建 `problem_type`，写入 `10_inbox/debug/` 并返回低置信诊断；
  * **周期 2（离线问题驱动实战校验）**：委托外部知识库/规划代理在受控环境中执行沙盒召回与零退化回归，通过后晋升 `10_inbox/release/` 并由人工审批合入 `20_wiki/`。

### 3. 级联剪枝与扁平收口规则
* **`问题类型`级联备注 1**：日志可能同时命中复数个 `problem_type` 的`高区分度表征`，往往是因为上游故障（如 OOM 强杀、依赖缺失）引发了下游派生报错（如编译/链接中断）。
* **`问题类型`级联备注 2**：在构建与测试流水线中，存在明确物理因果或阶段先后关系的故障，已在 `relations.yaml` 中建模为有向无环图（DAG）。
* **`问题类型`级联备注 3（剪枝优先 + 扁平兜底）**：当命中复数 `problem_type` 时，优先依据 `relations` DAG 裁剪存在上游因果路径的下游派生项；若剪枝后仅剩唯一上游根因，则升级锁定为【根因】；若剪枝后仍剩多个无因果边的并发故障，则放弃跨类猜测，全部收口为按首现行号升序排列的扁平【根因候选】列表（`CASCADE_CANDIDATES`）并生成人工待审卡。

### 4. `Core` 多规则累加收敛规则
* **`Core收敛`规则备注 1**：锁定目标 `problem_type` 后，先加载该类的默认 `core_fields` 兜底值，再将命中的所有共现`低区分度表征`特化规则按条件特异性递增逐条叠加（`update`），形成完整结构化根因画像。

### 5. 一阶形式化逻辑约束（C1–C12）
* **`约束`备注 1 (`C1` 满射激活)**：$\forall T \in \text{problem\_type}, \exists S \in \text{高区分度表征}, \text{Activate}(S, T)$
* **`约束`备注 2 (`C2` 歧义词子集)**：$\forall r \in \text{共现路由}, r.\text{ambiguous\_tokens} \subseteq \text{低区分度表征}$
* **`约束`备注 3 (`C3` 单射消歧)**：$\forall S \in \text{高区分度表征}, \exists! T \in \text{problem\_type}, \text{Activate}(S, T)$
* **`约束`备注 4 (`C4` 首现行号确定性)**：所有候选保留原始 1-based 行号，并按 `(first_seen_line, problem_type)` 升序排列。
* **`约束`备注 5 (`C5` 互斥完备划分)**：$\text{高区分度表征} \cap \text{低区分度表征} = \emptyset$
* **`约束`备注 6 (`C6` 类内指纹无重复)**：$\forall T \in \text{problem\_type}$，类内 `patterns` 集合两两不等，与 C3 共同构成双射。
* **`约束`备注 7 (`C7` 噪声严格隔离)**：$\text{噪声丢弃集} \cap (\text{高区分度表征} \cup \text{低区分度表征}) = \emptyset$，且 $\neg\exists T, \text{Activate}(S_{\text{low}}, T)$。
* **`约束`备注 8 (`C8` 局部滑窗触发)**：共现组合仅在 $|\text{line}(S_{\text{ctx}}) - \text{line}(S_{\text{amb}})| \le \text{window\_lines}$ 时触发。
* **`约束`备注 9 (`C9` 滑窗下界合法)**：$\forall r \in \text{共现路由}, r.\text{window\_lines} \ge 1$。
* **`约束`备注 10 (`C10` 上下文词子集)**：$\forall r \in \text{共现路由}, r.\text{context\_tokens} \subseteq \text{低区分度表征}$。
* **`约束`备注 11 (`C11` 共现目标合法)**：$\forall r \in \text{共现路由}, r.\text{problem\_type} \in \text{problem\_type} \land r.\text{ambiguous\_tokens} \neq \emptyset$。
* **`约束`备注 12 (`C12` 拓扑关系无环)**：`relations` 中 `Causative` 与 `Precedes` 边构成的有向图必须为 DAG（无环），且端点均已定义。

### 6. 日志前置清洗规范
* **`日志清洗`备注 1**：根据`错误锚点`执行上下 `N` 行滑动窗口截取（默认 `±10` 行，窗口大小 20），获取候选切片。
* **`日志清洗`备注 2**：`错误锚点`集合为 `(ERROR, FAILED, Exception)`（忽略大小写）。
* **`日志清洗`备注 3**：窗口候选按自然时序合并去重；若两个`错误锚点`距离小于 20 行，执行区间合并（Interval Merging）避免重复扫描。

---

## 二、 构建域（`category: build`）细粒度问题类型冷启动基线

> **说明**：为满足下游知识库检索与动作派发的精准性，原粗粒度 `[构建与依赖冲突]` 拆解为以下 6 个正交的细粒度 `problem_type`（均归属 `category: build`）。

### 1. `Core` 根因画像标准字段契约
* **`conflict_type`**（冲突/异常类型）：`Artifact_Missing`（产物/版本缺失） | `Arch_Mismatch`（目标架构失配） | `Version_Conflict`（版本解析冲突） | `ABI_API_Incompatible`（符号/头文件不兼容）
* **`target_component`**（作用对象）：`3rd_Party`（第三方组件） | `内部二方库/子模块` | `基础工具链/编译器(Toolchain)` | `系统动态库(.so/.dll)`
* **`blocked_stage`**（阻断阶段）：`Fetch/Download` | `Compile` | `Link` | `Package/Deploy` | `构件测试(LLT/UT)`

### 2. 高区分度指纹词元映射（满足 C1、C3、C6）

| 细粒度 `problem_type` | 语义释义 | 高区分度指纹正则（`patterns`） | 默认 `Core` 归因 |
| :--- | :--- | :--- | :--- |
| **`artifact_missing`** | 制品/依赖包缺失 | `artget error.*source file not exist: (?P<artifact_path>[^\n]+)`<br>`decompress (?P<package>\S+) package failed`<br>`Could not find artifact (?P<artifact>\S+)`<br>`cannot find -l(?P<lib_name>\S+)` | `conflict_type: Artifact_Missing`<br>`target_component: 系统动态库(.so/.dll)`<br>`blocked_stage: Link` |
| **`dependency_resolution`** | 依赖版本解析失败 | `Could not find a version that satisfies the requirement (?P<package>[A-Za-z0-9_.\-]+)`<br>`No matching distribution found for (?P<package>[A-Za-z0-9_.\-]+)` | `conflict_type: Artifact_Missing`<br>`target_component: 3rd_Party`<br>`blocked_stage: Fetch/Download` |
| **`version_conflict`** | 依赖树版本冲突 | `unable to resolve dependency` | `conflict_type: Version_Conflict`<br>`target_component: 3rd_Party`<br>`blocked_stage: Fetch/Download` |
| **`arch_mismatch`** | 目标架构失配 | `incompatible target`<br>`file in wrong format`<br>`skipping incompatible (?P<target>\S+) when searching for -l(?P<lib_name>\S+)`<br>`GLIBC_(?P<glibc_version>[0-9.]+) not found` | `conflict_type: Arch_Mismatch`<br>`target_component: 系统动态库(.so/.dll)`<br>`blocked_stage: Link` |
| **`compile_error`** | 编译期头文件/符号报错 | `fatal error: (?P<header>.*\.(?:h\|hpp)): No such file or directory`<br>`error: (?P<identifier>[A-Za-z0-9_]+) was not declared in this scope` | `conflict_type: ABI_API_Incompatible`<br>`target_component: 基础工具链/编译器(Toolchain)`<br>`blocked_stage: Compile` |
| **`link_error`** | 链接期符号未定义/重定义 | `undefined reference to \`?(?P<symbol>[A-Za-z0-9_:]+)`<br>`multiple definition of \`?(?P<symbol>[A-Za-z0-9_:]+)` | `conflict_type: ABI_API_Incompatible`<br>`target_component: 系统动态库(.so/.dll)`<br>`blocked_stage: Link` |

### 3. `Core` 特化叠加收敛表（`convergence_rules`）

| 目标 `problem_type` | 共现低区分度词元（`low_token_patterns`） | 叠加覆盖的 `Core` 字段 | 真实案例参考 |
| :--- | :--- | :--- | :--- |
| `artifact_missing` | `tool_links` / `glog` / `open source` / `artifactory` / `nexus` | `target_component: 3rd_Party`, `blocked_stage: Fetch/Download` | `backup artget error. source file not exist: ***//tool_links/artget` |
| `artifact_missing` | `x86` / `aarch64` / `64-bit` | `conflict_type: Arch_Mismatch` | `cannot find -lfoo` 伴随 `skipping incompatible` / `x86` |
| `compile_error` | `glog` / `3rd` / `cmpt` | `target_component: 3rd_Party` | 升级三方件后头文件版本不兼容 |

---

## 附录

### 1. 全局低区分度表征池（预编译正则匹配，满足 C5、C7）
* **进程退出与强杀类**：`exit 1` | `exit 2` | `exit 127` | `exit 137` | `exit 143` | `Killed` | `Aborted` | `Segmentation fault` | `script returned exit code \d+`
* **超时与卡死类**：`Timeout` | `Timed out` | `timed out after \d+s` | `Operation timed out` | `Watchdog` | `No output received`
* **流水线通用终止类**：`Build failed` | `Job failed` | `Step failed` | `Failed to complete this step` | `make: \*\*\* \[all\] Error` | `ninja: build stopped` | `Finished: FAILURE`
* **内存安全崩溃类**：`AddressSanitizer: heap-use-after-free` | `AddressSanitizer: SEGV` | `AddressSanitizer: stack-buffer-overflow`
* **多义系统错误类**：`No such file or directory` | `Permission denied` | `Connection refused` | `cannot open shared object file` | `404 Not Found` | `undefined symbol:`
* **领域上下文修饰词**：`tool_links` | `glog` | `open source` | `3rd` | `cmpt` | `x86` | `aarch64` | `64-bit` | `build/` | `\.so` | `\.a` | `\.dll` | `lib` | `CMakeFiles` | `ldd` | `dlopen` | `LLT` | `gtest` | `pytest` | `futex` | `Out of memory` | `oom-killer` | `cgroup` | `artifactory` | `nexus` | `pip` | `mvn` | `npm` | `artget` | `\.tar\.gz` | `\.whl` | `\.jar` | `version` | `conflict`
* **非日志管理噪声（直接过滤丢弃，满足 C7）**：`修复超时` | `已自动处理` | `机器人已回复`

### 2. 共现降级路由表（满足 C2、C8、C9、C10、C11）

| 核心多义表征（`ambiguous_tokens`） | 上下文共现表征（`context_tokens`） | 滑窗（行） | 路由目标 `problem_type` | 典型物理含义说明 |
| :--- | :--- | :---: | :--- | :--- |
| `cannot open shared object file` | `LLT` / `build/` / `ldd` / `\.so` | 3 | `artifact_missing` | 构建产物验证阶段动态库未就位 |
| `No such file or directory` | `\.so` / `\.a` / `lib` / `CMakeFiles` | 3 | `artifact_missing` | 链接期或打包期依赖库文件缺失 |
| `404 Not Found` | `artifactory` / `nexus` / `\.tar\.gz` / `\.whl` / `\.jar` | 3 | `artifact_missing` | 制品仓库无对应版本产物 |
| `undefined symbol:` | `dlopen` / `\.so` / `ldd` | 3 | `link_error` | 运行期动态库符号缺失 |
| `Timeout` / `exit 137` | `artifactory` / `nexus` / `pip` / `mvn` / `npm` / `artget` | 5 | `dependency_resolution` | 外部依赖源拉取超时卡死 |
| `Timeout` / `timed out after \d+s` | `LLT` / `gtest` / `pytest` / `futex` | 5 | `test_failure` | 测试用例死循环或锁竞争卡死 |
| `Killed` / `exit 137` | `Out of memory` / `oom-killer` / `cgroup` | 5 | `oom_killed` *(待经 10_inbox 晋升)* | 编译或测试内存超限触发系统强杀 |
| `AddressSanitizer: (heap-use-after-free\|SEGV)` | `LLT` / `gtest` | 5 | `memory_defect` *(待经 10_inbox 晋升)* | 测试用例内存安全缺陷 |
