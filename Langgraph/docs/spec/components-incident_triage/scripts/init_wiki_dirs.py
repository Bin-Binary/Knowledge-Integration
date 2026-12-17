from __future__ import annotations

import sys
from pathlib import Path

_DEFAULT_BASE = Path(__file__).resolve().parent / "corpora" / "20_wiki"

_NOISE_POOL_YAML = """# ==============================================================================
# [正式权威词典] 全局低区分度表征池 (noise_pool.yaml)
# 维护方式: 人工维护 (不参与 10_inbox 自动合入)
# 形式化约束:
#   - 约束5 (互斥完备): 本池内所有正则严禁与 issues_categorize/*.yaml 中的高区分度 LU 重叠
#   - 约束7 (单点噪声): 命中本池词元不具备独立激活任何 Frame 的能力，仅作为上下文修饰或共现组合因子
# ==============================================================================

# [str] 配置结构版本号
schema_version: "1.0.0"

# [str] 文件定位与约束声明
description: "全局低区分度表征池：单点命中视为噪声，不具备独立激活任何 Frame 的能力"

# [list[regex str]] 直接丢弃的非日志管理噪声 (阶段1窗口切片前整行过滤剔除)
discard_patterns:
  - "修复超时"

# [dict[str, list[regex str]]] 按语义类别分组的低区分度词元池 (供共现路由表组合与槽位快速判定使用)
low_discriminative_tokens:
  # 1. 进程退出码与信号强杀类
  process_exit:
    - "exit 1"
    - "exit 2"
    - "exit 127"
    - "exit 137"
    - "exit 143"
    - "Killed"
    - "Aborted"
    - "Segmentation fault"
    - "script returned exit code \\\\d+"

  # 2. 超时与进程卡死类
  timeout_hang:
    - "Timeout"
    - "Timed out"
    - "timed out after \\\\d+s"
    - "Operation timed out"
    - "Watchdog"
    - "No output received"

  # 3. CI 流水线通用终止包装类
  pipeline_generic:
    - "Build failed"
    - "Job failed"
    - "Step failed"
    - "Failed to complete this step"
    - "make: \\\\*\\\\*\\\\* \\\\[all\\\\] Error"
    - "ninja: build stopped"
    - "Finished: FAILURE"

  # 4. 内存安全检测工具通用报错类
  memory_sanitizer:
    - "AddressSanitizer: heap-use-after-free"
    - "AddressSanitizer: SEGV"
    - "AddressSanitizer: stack-buffer-overflow"

  # 5. 多义系统级报错类 (需结合上下文修饰词才能确定归属大类)
  ambiguous_system_errors:
    - "No such file or directory"
    - "Permission denied"
    - "Connection refused"
    - "cannot open shared object file"
    - "404 Not Found"
    - "undefined symbol: .*"

  # 6. 领域上下文修饰词 (与多义词组合构成共现路由，或触发高区分度 LU 的 context_overrides)
  context_modifiers:
    - "tool_links"
    - "glog"
    - "open source"
    - "x86"
    - "aarch64"
    - "64-bit"
    - "3rd"
    - "cmpt"
    - "\\\\.jar"
    - "\\\\.war"
    - "nexus"
    - "version"
    - "conflict"
    - "LLT"
    - "build/"
    - "ldd"
    - "\\\\.so"
    - "\\\\.a"
    - "lib"
    - "CMakeFiles"
    - "artifactory"
    - "\\\\.tar\\\\.gz"
    - "\\\\.whl"
    - "dlopen"
    - "pip"
    - "mvn"
    - "npm"
    - "artget"
    - "gtest"
    - "pytest"
    - "futex"
    - "Out of memory"
    - "oom-killer"
    - "cgroup"
    - "mockcpp"
    - "\\\\d+\\\\.\\\\d+\\\\.\\\\d+"
"""

_RELATIONS_YAML = """# ==============================================================================
# [正式权威词典] 框架间拓扑关系有向无环图 (relations.yaml)
# 维护方式: 人工维护 (不参与 10_inbox 自动合入)
# 运行时用途: 当单条日志同时激活多个 Frame (级联报错) 时，在阶段3基于本图裁剪下游派生框架，锁定最上游根因
# 形式化约束: 所有有向边必须构成 DAG (有向无环图)，启动期由 TaxonomyLoader 执行环路检测
# ==============================================================================

schema_version: "1.0.0"
description: "Frame 间拓扑关系有向无环图（DAG）：用于多 Frame 级联激活时的上游根因剪枝"

# [list[dict]] 框架间有向拓扑边集合
relations:
  - # [str] 上游源框架 ID (必须对应 issues_categorize/*.yaml 中的 frame_id)
    source: COMPUTE_RESOURCE_BOTTLENECK
    # [str] 下游目标框架 ID
    target: BUILD_DEPENDENCY_CONFLICT
    # [enum] 关系类型:
    #   - Causative: source 物理上直接引发 target (强因果，剪枝优先级最高)
    #   - Precedes:  source 在流水线阶段上先于 target (阶段先后，上游阻断导致下游失效)
    #   - Inherits:  source 为 target 的泛化父框架 (子框架继承父框架 Core 槽位定义)
    type: Causative
    # [float, 0.0~1.0] 拓扑边置信权重
    weight: 1.0
    # [str] 该因果/先后关系的物理机理说明
    rationale: "内存溢出(OOM)或磁盘满强杀编译器/拉取进程，进而表现为依赖解压或链接失败"

  - source: COMPUTE_RESOURCE_BOTTLENECK
    target: CODE_LOGIC_CONCURRENCY_DEFECT
    type: Causative
    weight: 1.0
    rationale: "测试容器资源耗尽触发 cgroup/oom-killer 强杀，表现类似测试进程异常崩溃"

  - source: BUILD_DEPENDENCY_CONFLICT
    target: CODE_LOGIC_CONCURRENCY_DEFECT
    type: Precedes
    weight: 0.8
    rationale: "构建与依赖拉取阶段严格先于单元测试/集成测试执行阶段"
"""

_CO_OCCURRENCE_YAML = """# ==============================================================================
# [正式权威词典] 共现降级路由表 (co_occurrence.yaml)
# 维护方式: 人工冷启动 + 接收 10_inbox/release/co_occurrence/ 自动合入
# 运行时用途: 仅当日志未命中任何高区分度 LU 时，在阶段2执行多义词与上下文词的组合降级匹配
# 形式化约束 (约束2 & 约束10): ambiguous_patterns 与 context_any_patterns 中的所有词元必须已在 noise_pool.yaml 中注册
# ==============================================================================

schema_version: "1.0.0"
description: "共现降级路由表：仅当高区分度 LU 未命中时激活；所有词元必须严格属于 noise_pool.yaml"

# [list[dict]] 共现路由规则列表
co_occurrence_routes:
  - # [str] 共现规则全局唯一 ID
    id: co_so_not_open
    # [list[regex str]] 核心多义低区分度词元列表 (命中任一即可)
    ambiguous_patterns:
      - "cannot open shared object file"
    # [list[regex str]] 伴随上下文低区分度词元列表 (命中任一即可，与 ambiguous_patterns 构成逻辑 AND)
    context_any_patterns:
      - "LLT"
      - "build/"
      - "ldd"
      - "\\\\.so"
    # [str] 组合命中后跳转激活的目标 Frame ID
    target_frame: BUILD_DEPENDENCY_CONFLICT
    # [dict] 激活目标大类后，默认填充的 Core 必填根因画像槽位
    default_core_fill:
      Conflict_Type: Artifact_Missing
      Target_Component: System_Shared_Lib
    # [str] 该共现组合对应的物理故障场景说明
    description: "构建产物验证阶段动态库未就位"

  - id: co_lib_no_such_file
    ambiguous_patterns:
      - "No such file or directory"
    context_any_patterns:
      - "\\\\.so"
      - "\\\\.a"
      - "lib"
      - "CMakeFiles"
    target_frame: BUILD_DEPENDENCY_CONFLICT
    default_core_fill:
      Conflict_Type: Artifact_Missing
      Target_Component: System_Shared_Lib
    description: "链接期或打包期依赖库文件缺失"

  - id: co_repo_404
    ambiguous_patterns:
      - "404 Not Found"
    context_any_patterns:
      - "artifactory"
      - "nexus"
      - "\\\\.tar\\\\.gz"
      - "\\\\.whl"
      - "\\\\.jar"
      - "\\\\d+\\\\.\\\\d+\\\\.\\\\d+"
    target_frame: BUILD_DEPENDENCY_CONFLICT
    default_core_fill:
      Conflict_Type: Artifact_Missing
      Target_Component: 3rd_Party
    description: "制品仓库无对应版本产物"

  - id: co_dlopen_undef_symbol
    ambiguous_patterns:
      - "undefined symbol: .*"
    context_any_patterns:
      - "dlopen"
      - "\\\\.so"
      - "ldd"
    target_frame: BUILD_DEPENDENCY_CONFLICT
    default_core_fill:
      Conflict_Type: ABI_API_Incompatible
      Target_Component: System_Shared_Lib
    description: "运行期动态库符号缺失"

  - id: co_fetch_timeout
    ambiguous_patterns:
      - "Timeout"
      - "exit 137"
    context_any_patterns:
      - "artifactory"
      - "nexus"
      - "pip"
      - "mvn"
      - "npm"
      - "artget"
    target_frame: BUILD_DEPENDENCY_CONFLICT
    default_core_fill:
      Conflict_Type: Artifact_Missing
      Target_Component: 3rd_Party
    description: "外部依赖源拉取超时卡死"

  - id: co_test_deadlock_timeout
    ambiguous_patterns:
      - "Timeout"
      - "timed out after \\\\d+s"
    context_any_patterns:
      - "LLT"
      - "gtest"
      - "pytest"
      - "futex"
    target_frame: CODE_LOGIC_CONCURRENCY_DEFECT
    default_core_fill:
      Defect_Type: Deadlock_Or_Hang
      Execution_Phase: Unit_Test
    description: "测试用例死循环或锁竞争卡死"

  - id: co_asan_memory_defect
    ambiguous_patterns:
      - "AddressSanitizer: heap-use-after-free"
      - "AddressSanitizer: SEGV"
      - "AddressSanitizer: stack-buffer-overflow"
    context_any_patterns:
      - "LLT"
      - "gtest"
      - "mockcpp"
    target_frame: CODE_LOGIC_CONCURRENCY_DEFECT
    default_core_fill:
      Defect_Type: Memory_Corruption
      Execution_Phase: Unit_Test
    description: "测试用例内存安全缺陷"

  - id: co_oom_killed
    ambiguous_patterns:
      - "Killed"
      - "exit 137"
    context_any_patterns:
      - "Out of memory"
      - "oom-killer"
      - "cgroup"
    target_frame: COMPUTE_RESOURCE_BOTTLENECK
    default_core_fill:
      Resource_Type: Memory_OOM
      Victim_Process: Compiler_Or_Test_Runner
    description: "编译或测试内存超限触发系统强杀"
"""

_FRAME_BUILD_DEPENDENCY = """# ==============================================================================
# [正式语义框架] 构建与依赖冲突 (issues_categorize/build_dependency.yaml)
# 维护方式: 人工冷启动 + 接收 10_inbox/release/issues_categorize/build_dependency__*.yaml 自动合入
# 形式化约束 (约束1 & 约束3): lexical_units 中的每条 pattern 必须跨所有 Frame 全局唯一 (单射消歧)
# ==============================================================================

# [str] 框架全局唯一大写标识 (供 relations.yaml 与 co_occurrence.yaml 引用)
frame_id: BUILD_DEPENDENCY_CONFLICT

# [str] 面向前端与报告展示的中文大类名称
display_name: 构建与依赖冲突

# [enum] 框架状态: active (参与正式路由) | draft (冷启动草稿，允许少量占位指纹)
status: active

# [str] 该问题大类的核心物理因果链描述 (供 LLM 弹性填槽与在线兜底理解语义边界)
causality: "构建/依赖解析异常 -> 编译链接/产物就位失败"

# [dict] 核心框架元素 (Core FE): 决定问题归属的必填根因画像维度
core_elements:
  Conflict_Type:
    # [bool] 是否为必填槽位 (若确定性快捷填槽未填满，将触发阶段4轻量 LLM 枚举选择)
    required: true
    # [str] 兜底默认枚举值 (当 LLM 不可用或校验失败时回退使用)
    default: Artifact_Missing
    # [list[str]] 封闭枚举集合 (严禁输出枚举外自由文本)
    enum:
      - Artifact_Missing
      - Arch_Mismatch
      - Version_Conflict
      - ABI_API_Incompatible
  Target_Component:
    required: true
    default: 3rd_Party
    enum:
      - 3rd_Party
      - Internal_Submodule
      - Toolchain
      - System_Shared_Lib

# [dict] 外围框架元素 (Peripheral FE): 补充排障上下文的选填槽位，不改变问题定性
peripheral_elements:
  Trigger_Source:
    enum:
      - MR/版本升级
      - 分支合并
      - 构建参数/架构切换
      - 制品库/镜像源变更
  Blocked_Stage:
    enum:
      - 依赖拉取(Fetch/Download)
      - 编译(Compile)
      - 链接(Link)
      - 打包/部署
      - 构件测试(LLT/UT)

# [list[dict]] 高区分度词元单元 (Lexical Units): 命中即强激活本 Frame
lexical_units:
  - # [str] 词元唯一 ID
    id: lu_artget_not_exist
    # [regex str] 高区分度指纹正则 (跨 Frame 严格单射)
    pattern: "artget error.*source file not exist"
    # [dict, 可选] 确定性快捷填槽: 命中本正则时直接填充的槽位值
    quick_fill:
      Conflict_Type: Artifact_Missing
      Target_Component: 3rd_Party
    # [list[dict], 可选] 上下文共现覆写: 当同时命中特定低区分度修饰词时覆盖默认填槽
    context_overrides:
      - any_low_patterns: ["tool_links", "\\\\d+\\\\.\\\\d+\\\\.\\\\d+"]
        fill:
          Conflict_Type: Artifact_Missing
          Target_Component: 3rd_Party

  - id: lu_decompress_failed
    pattern: "decompress.*package failed"
    quick_fill:
      Conflict_Type: Artifact_Missing
      Target_Component: 3rd_Party

  - id: lu_maven_artifact_missing
    pattern: "Could not find artifact .*"
    quick_fill:
      Conflict_Type: Artifact_Missing
      Target_Component: 3rd_Party

  - id: lu_pip_dist_missing
    pattern: "No matching distribution found for .*"
    quick_fill:
      Conflict_Type: Artifact_Missing
      Target_Component: 3rd_Party

  - id: lu_dependency_resolve
    pattern: "unable to resolve dependency"
    quick_fill:
      Conflict_Type: Version_Conflict
      Target_Component: 3rd_Party

  - id: lu_header_missing
    pattern: "fatal error: .*\\\\.(h|hpp): No such file or directory"
    quick_fill:
      Conflict_Type: Artifact_Missing
    context_overrides:
      - any_low_patterns: ["3rd", "cmpt", "\\\\d+\\\\.\\\\d+\\\\.\\\\d+"]
        fill:
          Conflict_Type: ABI_API_Incompatible
          Target_Component: 3rd_Party

  - id: lu_linker_lib_missing
    pattern: "cannot find -l.*"
    quick_fill:
      Conflict_Type: Artifact_Missing
      Target_Component: System_Shared_Lib
    context_overrides:
      - any_low_patterns: ["x86", "aarch64", "64-bit"]
        fill:
          Conflict_Type: Arch_Mismatch
          Target_Component: System_Shared_Lib

  - id: lu_undefined_ref
    pattern: "undefined reference to .*"
    quick_fill:
      Conflict_Type: ABI_API_Incompatible

  - id: lu_multiple_def
    pattern: "multiple definition of .*"
    quick_fill:
      Conflict_Type: ABI_API_Incompatible

  - id: lu_incompatible_target
    pattern: "incompatible target"
    quick_fill:
      Conflict_Type: Arch_Mismatch
      Target_Component: System_Shared_Lib

  - id: lu_wrong_format
    pattern: "file in wrong format"
    quick_fill:
      Conflict_Type: Arch_Mismatch
      Target_Component: System_Shared_Lib

  - id: lu_skipping_incompatible
    pattern: "skipping incompatible .* when searching for -l.*"
    quick_fill:
      Conflict_Type: Arch_Mismatch
      Target_Component: System_Shared_Lib

  - id: lu_glibc_missing
    pattern: "GLIBC_.* not found"
    quick_fill:
      Conflict_Type: Arch_Mismatch
      Target_Component: System_Shared_Lib
"""

_FRAME_CODE_CONCURRENCY = """# ==============================================================================
# [正式语义框架] 代码逻辑与并发缺陷 (issues_categorize/code_concurrency.yaml)
# 维护方式: 人工冷启动 + 接收 10_inbox/release/issues_categorize/code_concurrency__*.yaml 自动合入
# ==============================================================================

# [str] 框架全局唯一大写标识
frame_id: CODE_LOGIC_CONCURRENCY_DEFECT

# [str] 面向前端与报告展示的中文大类名称
display_name: 代码逻辑与并发缺陷

# [enum] 框架状态: active | draft (冷启动草稿，待 SPEC_02 演化补全)
status: draft

# [str] 核心物理因果链描述
causality: "代码空指针/越界/断言失败或锁竞争 -> 进程异常崩溃或测试用例失败"

# [dict] 核心框架元素 (Core FE)
core_elements:
  Defect_Type:
    required: true
    default: Assertion_Or_Logic_Failure
    enum:
      - Assertion_Or_Logic_Failure
      - Memory_Corruption
      - Deadlock_Or_Hang
      - Unhandled_Runtime_Exception
  Execution_Phase:
    required: true
    default: Unit_Test
    enum:
      - Unit_Test
      - Integration_Test
      - Static_Analysis

# [dict] 外围框架元素 (Peripheral FE)
peripheral_elements:
  Suspect_Module:
    enum:
      - Business_Logic
      - Concurrency_Primitive
      - Mock_Or_Test_Fixture

# [list[dict]] 高区分度词元单元 (满足约束1: 每个 Frame 至少拥有 1 个高区分度 LU)
lexical_units:
  - id: lu_gtest_failure
    pattern: "\\\\[  FAILED  \\\\] .*\\\\..*"
    quick_fill:
      Defect_Type: Assertion_Or_Logic_Failure
      Execution_Phase: Unit_Test

  - id: lu_pytest_assertion
    pattern: "AssertionError: .*"
    quick_fill:
      Defect_Type: Assertion_Or_Logic_Failure
      Execution_Phase: Unit_Test
"""

_FRAME_COMPUTE_RESOURCE = """# ==============================================================================
# [正式语义框架] 算力与资源瓶颈 (issues_categorize/compute_resource.yaml)
# 维护方式: 人工冷启动 + 接收 10_inbox/release/issues_categorize/compute_resource__*.yaml 自动合入
# ==============================================================================

# [str] 框架全局唯一大写标识
frame_id: COMPUTE_RESOURCE_BOTTLENECK

# [str] 面向前端与报告展示的中文大类名称
display_name: 算力与资源瓶颈

# [enum] 框架状态: active | draft (冷启动草稿，待 SPEC_02 演化补全)
status: draft

# [str] 核心物理因果链描述
causality: "宿主/容器内存、磁盘或网络配额耗尽 -> 进程被内核强杀或 IO 失败"

# [dict] 核心框架元素 (Core FE)
core_elements:
  Resource_Type:
    required: true
    default: Memory_OOM
    enum:
      - Memory_OOM
      - Disk_Space_Full
      - File_Descriptor_Exhausted
      - Network_Quota_Or_DNS
  Victim_Process:
    required: true
    default: Compiler_Or_Test_Runner
    enum:
      - Compiler_Or_Test_Runner
      - Package_Manager
      - Container_Runtime

# [dict] 外围框架元素 (Peripheral FE)
peripheral_elements:
  Infra_Layer:
    enum:
      - CI_Worker_Node
      - K8s_Pod_Cgroup
      - Remote_Artifact_Storage

# [list[dict]] 高区分度词元单元
lexical_units:
  - id: lu_no_space_left
    pattern: "No space left on device"
    quick_fill:
      Resource_Type: Disk_Space_Full
      Victim_Process: Compiler_Or_Test_Runner

  - id: lu_too_many_open_files
    pattern: "Too many open files"
    quick_fill:
      Resource_Type: File_Descriptor_Exhausted
      Victim_Process: Compiler_Or_Test_Runner
"""


def init_wiki_tree(base_dir: str | Path = _DEFAULT_BASE) -> Path:
    """初始化 20_wiki 正式权威词典目录树，并生成带全量字段注释的冷启动 YAML 模板"""
    root = Path(base_dir).resolve()
    files = {
        "noise_pool.yaml": _NOISE_POOL_YAML,
        "relations.yaml": _RELATIONS_YAML,
        "co_occurrence.yaml": _CO_OCCURRENCE_YAML,
        "issues_categorize/build_dependency.yaml": _FRAME_BUILD_DEPENDENCY,
        "issues_categorize/code_concurrency.yaml": _FRAME_CODE_CONCURRENCY,
        "issues_categorize/compute_resource.yaml": _FRAME_COMPUTE_RESOURCE,
    }
    for rel_path, content in files.items():
        target = root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return root


if __name__ == "__main__":
    target_dir = sys.argv[1] if len(sys.argv) > 1 else _DEFAULT_BASE
    created_root = init_wiki_tree(target_dir)
    print(f"[OK] 已生成 20_wiki 目录结构与带字段注释的冷启动文件: {created_root}")
