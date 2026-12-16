# 构建问题分类(粗粒度)
> 冷启动版本，由人工编写。先做`Core`的两项，1.症状表征词元用于反向激活【问题类型】; 2.`Core`的填充选项
> 症状表征词备注1: 表征分为两类: 1.`高区分度表征`（指纹级特征，直接锁定大类） 2.`低区分度表征`（通用级/级联症状，必须降权或过滤）
> 症状表征词备注2: `低区分度表征`用于`共现表征`的候选列表
> 症状表征词备注3: `共现表征`用于路由降级/多义消歧
> 症状表征词备注4: `问题类型`只保留`高区分度表征`；`低区分度表征`和`共现表征`在`附录`
> 命题1：该分类设计中，∀T ∈ `问题类型`，∃S ∈ `高区分度表征`，Activate(S,T)
> 命题2：该分类设计中，`共现表征` ⊆ `低区分度表征`
> 命题3：该分类设计中，∀S ∈ `高区分度表征`，∃!T ∈ `问题类型`，Activate(S,T)
> 路由规则1（直达）：解析工具扫描日志，过滤`附录.低区分度表征`；若命中第一条 `高区分度表征`，直接路由到唯一映射的`问题类型`并终止扫描。
> 路由规则2（降级路径 - 共现消歧）：若全量向上回溯未命中任何 `高区分度表征`（即日志中仅存在 `低区分度表征`），查询 `附录.共现路由表`，执行组合匹配并跳转路由`问题类型`。
> 路由规则3（兜底路径 - AI派生 -> 人工确认）：若既无 `高区分度表征`，也无法通过 `共现表征` 消除歧义，则路由至 `[未知/待归类]` 队列，由 AI 聚类归纳新特征并提交人工确认，反哺扩充指纹库。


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

### 高区分度表征 (Fingerprint Tokens - 满足命题1与命题3)
* **依赖与制品拉取指纹**：
  * `Could not find artifact .*`
  * `不存在 .* 路径产物`
  * `No matching distribution found for .*`
  * `unable to resolve dependency` / `ERESOLVE unable to resolve dependency tree`
  * `404 Not Found` *(仅当伴随制品库域名、`.tar.gz`/`.whl`/`.jar` 或版本号正则时作为高区分度指纹)*
* **编译与链接符号指纹**：
  * `cannot find -l.*`
  * `fatal error: .*\.(h|hpp): No such file or directory` *(强绑定头文件后缀，满足命题3)*
  * `undefined reference to .*`
  * `multiple definition of .*`
* **目标架构失配指纹**：
  * `incompatible target`
  * `file in wrong format`
  * `skipping incompatible .* when searching for -l.*`
  * `GLIBC_.* not found` / `undefined symbol: .*`


---

## 附录

### 1. 全局低区分度表征池 (Global Low-Discriminative Tokens)
> **处理策略**：此类词元不具备独立激活任何 `[问题类型]` 的能力。命中时强制跳过并继续向上回溯；仅在路由规则 2 触发时作为多义词元或共现特征参与匹配。

* **进程退出与强杀类**：`exit 1` | `exit 2` | `exit 127` | `exit 137` | `exit 143` | `Killed` | `Aborted` | `Segmentation fault`
* **超时与卡死类**：`Timeout` | `Timed out` | `Operation timed out` | `Watchdog` | `No output received`
* **流水线通用终止类**：`Build failed` | `Job failed` | `Step failed` | `make: *** [all] Error` | `ninja: build stopped`
* **多义系统错误类**：`No such file or directory` | `Permission denied` | `Connection refused` | `cannot open shared object file`
* **非日志管理噪声（直接过滤丢弃）**：`修复超时`

### 2. 共现路由表 (Co-occurrence Routing Table - 支撑路由规则 2)
> **约束检查**：下表左侧两列的所有词元均严格属于 `附录 1` 或通用上下文词（满足 **命题 2：`共现表征` ⊆ `低区分度表征`**）。

| 核心多义表征 ($S_{amb}$) | 上下文共现表征 ($C$) | 路由目标大类 ($T$) | 典型物理含义说明 |
| :--- | :--- | :--- | :--- |
| `cannot open shared object file` | `LLT` / `build/` / `ldd` / `.so` | `[构建与依赖冲突]` | 构建产物验证阶段动态库未就位 |
| `No such file or directory` | `.so` / `.a` / `lib` / `CMakeFiles` | `[构建与依赖冲突]` | 链接期或打包期依赖库文件缺失 |
| `Timeout` / `exit 137` | `artifactory` / `nexus` / `pip` / `mvn` / `npm` | `[构建与依赖冲突]` | 外部依赖源拉取超时卡死 |
| `Timeout` / `exit 137` | `LLT` / `gtest` / `pytest` / `futex` | `[代码逻辑与并发缺陷]` *(待建)* | 测试用例死循环或锁竞争卡死 |
| `Killed` / `exit 137` | `Out of memory` / `oom-killer` / `cgroup` | `[算力与资源瓶颈]` *(待建)* | 编译或测试内存超限触发系统强杀 |
