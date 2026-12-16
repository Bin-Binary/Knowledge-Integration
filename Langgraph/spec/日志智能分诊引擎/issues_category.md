# 构建问题分类(粗粒度)
> 冷启动版本，由人工编写。先做`Core`的两项，1.表征词元，用于反向激活【问题类型】; 2.`Core`的填充选项，用于结构化收敛归因与根因画像

> `表征词元`备注1: 表征词元分为两类: 1.`高区分度表征`（指纹级特征，直接锁定大类） 2.`低区分度表征`（通用级/级联现象，必须降权或过滤）
> `表征词元`备注2: `低区分度表征`在路由中属于`噪声`; `低区分度表征`内部组合用于生成`共现表征`候选列表; `低区分度表征` + `高区分度表征`组合用于处理收敛填充候选问题
> `表征词元`备注3: `共现表征`用于路由降级。

> `路由`规则备注1（直达）：“解析工具全量扫描日志，双路匹配 高区分度表征 和 低区分度表征；若仅命中单一 问题类型 的 高区分度表征，直接锁定【根因】；若命中复数 问题类型 的 高区分度表征，触发级联降级规则（见级联备注3），输出【根因候选】列表。”
> `路由`规则备注2（降级路径）：若全量回溯未命中任何 `高区分度表征`（即日志中仅存在 `低区分度表征`），查询 `附录.共现路由表`，执行组合匹配并跳转路由`问题类型`。
> `路由`规则备注3（兜底路径: AI派生 -> 人工确认）：若既无 `高区分度表征`，也无法通过 `共现表征` 消除歧义，则路由至 `[未知/待归类]` 队列，由 AI 聚类归纳新特征并提交人工确认，反哺扩充指纹库。

> `Core收敛`规则备注1：路由到`问题类型`后，根据命中的`高区分度表征`与共现的`低区分度表征`组合，查询该类型下的`收敛填充表`，确定`Core`字段填充值。

> `问题类型`级联备注1：日志可能出现复数个`高区分度表征`命中复数个`问题类型`，但根因只能是最上游的`问题类型`，此时出现隐式`问题类型`级联。
> `问题类型`级联备注2：`问题类型`间的`级联问题`有强因果(跨域上下文完备不保证)、依赖传递(链长计数困难)...特征.
> `问题类型`级联备注3：基于备注1、3，当出现单/复数个`问题类型`时，放弃跨大类因果推理，全部收口为扁平化处理，【根因】-降级-> 【根因候选】

> `约束`备注1(`问题类型`的激活)：该分类设计中，∀T ∈ `问题类型`，∃S ∈ `高区分度表征`，Activate(S,T)
> `约束`备注2(`问题类型`的召回范围)：该分类设计中，`共现表征` ⊆ `低区分度表征`
> `约束`备注3(`问题类型`的消歧)：该分类设计中，∀S ∈ `高区分度表征`，∃!T ∈ `问题类型`，Activate(S,T)
> `约束`备注4(`问题类型`的表征挂载)：该分类设计中，∀T ∈ `问题类型`, Mount(S, T) → S ∈ `高区分度表征`
> `约束`备注5(`表征词元`互斥完备划分)：该分类设计中，`表征词元` = `高区分度表征` ∪ `低区分度表征` ∧ (`高区分度表征` ∩ `低区分度表征` = ∅)
> `约束`备注6(`高区分度表征`的满射)：该分类设计中，(∀T ∈ `问题类型`, ∃S ∈ `高区分度表征`, Activate(S, T)) ∧ (∀S ∈ `高区分度表征`, ∃!T ∈ `问题类型`, Activate(S, T))
> `约束`备注7(`低区分度表征`的罗生门Ⅰ)：该分类设计中，¬∃T ∈ `问题类型`, Activate(S, T)  (TreatAs(S, `噪声`))
> `约束`备注8(`低区分度表征`的罗生门Ⅱ)：该分类设计中，∀S1, S2 ∈ `低区分度表征` (S1 ≠ S2) → GenerateCandidate(Combine(S1, S2), `共现表征`)
> `约束`备注9(`低区分度表征`的罗生门Ⅲ)：该分类设计中，∀S_low ∈ `低区分度表征`, ∀S_high ∈ `高区分度表征` → FillCandidateQuestion(Combine(S_low, S_high))
> `约束`备注10(`共现表征`的构成与溯源)：该分类设计中，∀C ∈ `共现表征`, ∃S1, S2 ∈ 低区分度表征 (S1 ≠ S2 ∧ C = Combine(S1, S2)) ∧ StoreIn(C, 附录)
> `约束`备注11(`共现表征`的触发与降级)：该分类设计中，∀C ∈ `共现表征`, Trigger(C, 路由降级) ↔ (Hit(C) ∧ ¬∃S_high ∈ 高区分度表征, Hit(S_high))

## [构建与依赖冲突]
> **释义**：在代码编译、链接、依赖拉取或打包构建阶段，因依赖版本缺失、目标架构产物不匹配、依赖树冲突或构建脚本配置错误，导致构建产物未生成或测试执行失败的问题类别。
> **核心因果关系**：`构建/依赖解析异常` (Cause) ──[触发]──> `编译链接/产物就位失败` (Effect)

### Core - 决定问题归属的必要元素
* **冲突/异常类型 (Conflict_Type)**：[必填] 
  * 填充选项：`产物/版本缺失(Artifact_Missing)` | `目标架构不匹配(Arch_Mismatch)` | `版本解析冲突(Version_Conflict)` | `符号/头文件不兼容(ABI_API_Incompatible)`
* **作用对象 (Target_Component)**：[必填] 
  * 填充选项：`第三方组件(3rd_Party)` | `内部二方库/子模块` | `基础工具链/编译器(Toolchain)` | `系统动态库(.so/.dll)`

### Peripheral - 补充排障上下文的可选元素
* **触发变更源 (Trigger_Source)**：[选填] `MR/版本升级` | `分支合并` | `构建参数/架构切换` | `制品库/镜像源变更`
* **阻断阶段 (Blocked_Stage)**：[选填] `依赖拉取(Fetch/Download)` | `编译(Compile)` | `链接(Link)` | `打包/部署` | `构件测试(LLT/UT)`

### 高区分度表征 (Fingerprint Tokens - 满足约束备注1与约束备注3)
* **依赖与制品拉取指纹**：
  * `artget error.*source file not exist` — artget 制品拉取失败，制品库无对应版本/架构产物
  * `decompress.*package failed` — 依赖包解压失败，通常因制品下载不完整或版本不存在
  * `Could not find artifact .*` — Maven/Gradle 制品仓库找不到指定版本
  * `No matching distribution found for .*` — pip 找不到匹配平台/版本的发行包
  * `unable to resolve dependency` — 依赖树解析失败
* **编译与链接符号指纹**：
  * `fatal error: .*\.(h|hpp): No such file or directory` — 头文件缺失，强绑定后缀满足约束备注3
  * `cannot find -l.*` — 链接器找不到指定库
  * `undefined reference to .*` — 链接期符号未定义
  * `multiple definition of .*` — 链接期符号重复定义
* **目标架构失配指纹**：
  * `incompatible target`
  * `file in wrong format`
  * `skipping incompatible .* when searching for -l.*`
  * `GLIBC_.* not found`

### 收敛填充表 (Convergence Filling - 高区分度 + 低区分度组合 → Core字段)
> **用途**：根据命中的高区分度表征与共现的低区分度表征组合，确定 `Conflict_Type` 和 `Target_Component` 的填充值。

| 高区分度表征 ($S_{high}$) | 共现低区分度表征 ($S_{low}$) | Conflict_Type | Target_Component | 真实案例 |
| :--- | :--- | :--- | :--- | :--- |
| `artget error.*not exist` | `tool_links` / 版本号正则 | `Artifact_Missing` | `3rd_Party` | PUMA CMPT 1.1.270 升级后 x86/* 产物缺失，`backup artget error. source file not exist: ***//tool_links/artget` |
| `decompress.*package failed` | `glog` / `open source` / 包名 | `Artifact_Missing` | `3rd_Party` | `decompress glog package failed` / `decompress open source package failed` |
| `cannot find -l.*` | `x86` / `aarch64` / `64-bit` | `Arch_Mismatch` | `.so` / `3rd_Party` | — |
| `cannot find -l.*` | (无架构上下文) | `Artifact_Missing` | `.so` / `3rd_Party` | — |
| `fatal error: .*\.h: No such file` | `3rd` / `cmpt` / 版本号正则 | `ABI_API_Incompatible` | `3rd_Party` | — |
| `incompatible target` / `file in wrong format` | `x86` / `aarch64` | `Arch_Mismatch` | `.so` / `3rd_Party` | — |
| `Could not find artifact .*` | `.jar` / `.war` / `nexus` | `Artifact_Missing` | `3rd_Party` | — |
| `unable to resolve dependency` | `version` / `conflict` | `Version_Conflict` | `3rd_Party` | — |


---

## 附录

### 1. 全局低区分度表征池
> **处理策略**：此类词元不具备独立激活任何 `问题类型` 的能力

* **进程退出与强杀类**：`exit 1` | `exit 2` | `exit 127` | `exit 137` | `exit 143` | `Killed` | `Aborted` | `Segmentation fault` | `script returned exit code \d+`
* **超时与卡死类**：`Timeout` | `Timed out` | `timed out after \d+s` | `Operation timed out` | `Watchdog` | `No output received`
* **流水线通用终止类**：`Build failed` | `Job failed` | `Step failed` | `Failed to complete this step` | `make: *** [all] Error` | `ninja: build stopped` | `Finished: FAILURE`
* **内存安全崩溃类**：`AddressSanitizer: heap-use-after-free` | `AddressSanitizer: SEGV` | `AddressSanitizer: stack-buffer-overflow`
* **多义系统错误类**：`No such file or directory` | `Permission denied` | `Connection refused` | `cannot open shared object file` | `404 Not Found` | `undefined symbol: .*`
* **非日志管理噪声（直接过滤丢弃）**：`修复超时`

### 2. 共现路由表
> **约束检查**：下表左侧两列的所有词元均严格属于 `附录 1` 或通用上下文词（满足 **约束备注2：`共现表征` ⊆ `低区分度表征`**）。

| 核心多义表征 ($S_{amb}$) | 上下文共现表征 ($C$) | 路由目标大类 ($T$) | 典型物理含义说明 |
| :--- | :--- | :--- | :--- |
| `cannot open shared object file` | `LLT` / `build/` / `ldd` / `.so` | `[构建与依赖冲突]` | 构建产物验证阶段动态库未就位 |
| `No such file or directory` | `.so` / `.a` / `lib` / `CMakeFiles` | `[构建与依赖冲突]` | 链接期或打包期依赖库文件缺失 |
| `404 Not Found` | `artifactory` / `nexus` / `.tar.gz` / `.whl` / `.jar` / 版本号正则 | `[构建与依赖冲突]` | 制品仓库无对应版本产物 |
| `undefined symbol: .*` | `dlopen` / `.so` / `ldd` | `[构建与依赖冲突]` | 运行期动态库符号缺失 |
| `Timeout` / `exit 137` | `artifactory` / `nexus` / `pip` / `mvn` / `npm` / `artget` | `[构建与依赖冲突]` | 外部依赖源拉取超时卡死 |
| `Timeout` / `timed out after \d+s` | `LLT` / `gtest` / `pytest` / `futex` | `[代码逻辑与并发缺陷]` *(待建)* | 测试用例死循环或锁竞争卡死 |
| `Killed` / `exit 137` | `Out of memory` / `oom-killer` / `cgroup` | `[算力与资源瓶颈]` *(待建)* | 编译或测试内存超限触发系统强杀 |
| `AddressSanitizer: (heap-use-after-free\|SEGV)` | `LLT` / `gtest` / `mockcpp` | `[代码逻辑与并发缺陷]` *(待建)* | 测试用例内存安全缺陷 |
