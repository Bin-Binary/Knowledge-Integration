from __future__ import annotations

import sys
from pathlib import Path

_STAGES = ("debug", "release", "archived/merged", "archived/rejected")
_DEFAULT_BASE = Path(__file__).resolve().parent / "corpora" / "10_inbox"

_ISSUE_TEMPLATE = """# ==============================================================================
# [模板文件] 单个问题大类增量提案契约 (运行时引擎与合入脚本自动跳过 "_" 开头的文件)
# 正式生成文件命名规范: <target_stem>__<6位哈希>.yaml
#   - <target_stem>: 对应 corpora/20_wiki/issues_categorize/ 下的目标文件主干 (如 build_dependency)
#   - <6位哈希>:     对归一化后的 pattern 计算的确定性短哈希 (用于在线同类去重累加)
# ==============================================================================

# ------------------------------------------------------------------------------
# 1. 演化生命周期元数据 (合入 20_wiki 时会自动剥离，保留在 archived/merged 中审计)
# ------------------------------------------------------------------------------
evolution_meta:
  # [str] 提案全局唯一标识，严格等于文件名主干 (<target_stem>__<sig>)
  proposal_id: "<target_stem>__<sig>"

  # [enum] 当前所处生命周期阶段:
  #   - debug:    在线 LLM 兜底初次生成，未经过受控环境回归验证 (低置信)
  #   - release:  已通过离线批验证三道门禁，等待人工审批合入 (高置信)
  #   - merged:   已原子合入 corpora/20_wiki/ 正式词典库
  #   - rejected: 沙盒验证失败(正则过宽/冲突)或被人工驳回
  stage: "{stage}"

  # [enum] 提案合入动作类型:
  #   - append_lu: 向现有问题大类文件追加新的高区分度表征词元 (lexical_units)
  #   - new_frame: 现有大类均无法覆盖，提议新建一个独立的问题大类文件
  proposal_type: "append_lu"

  # [str] 对应 corpora/20_wiki/ 下的目标相对路径，供合入脚本确定性寻址
  target_relpath: "issues_categorize/<target_stem>.yaml"

  # [float, 0.0~1.0] 规则可信度评分:
  #   - debug 阶段在线初始值固定 <= 0.50
  #   - release 阶段需通过沙盒正向召回与黄金集零误报验证，晋升后 >= 0.85
  confidence: 0.45

  # [int] 累计命中该未知报错特征的真实 CI 任务样本数 (在线遇同 sig 自动 +1)
  sample_size: 1

  # [ISO-8601 str] 首次捕获并创建草案的 UTC 时间戳
  created_at: "YYYY-MM-DDTHH:MM:SSZ"

  # [ISO-8601 str] 最近一次在线样本累加或状态流转的 UTC 时间戳
  updated_at: "YYYY-MM-DDTHH:MM:SSZ"

  # [dict | null] 离线受控环境批验证报告摘要 (debug 阶段为 null，晋升 release 时写入):
  #   包含 verified_at, positive_recall_rate(正向召回率), golden_drift(黄金集篡改率=0)
  verification_report: null

# ------------------------------------------------------------------------------
# 2. 业务规则载荷 (与 corpora/20_wiki/issues_categorize/<target_stem>.yaml 1:1 同构)
#    注意: 若 proposal_type 为 new_frame，还需补充 frame_id, display_name, core_elements 等完整结构
# ------------------------------------------------------------------------------
lexical_units:
  - # [str] 词元唯一 ID，建议以 lu_auto_ 为前缀以区分人工编写指纹
    id: "lu_auto_<descriptive_name>"

    # [regex str] 高区分度指纹正则 (必须剥离路径/行号/时间戳等动态噪声)
    # 形式化约束: 必须满足跨 Frame 单射性，严禁与现有任何高区分度 LU 或 noise_pool 冲突
    pattern: "<HIGH_DISCRIMINATIVE_REGEX>"

    # [dict, 可选] 确定性快捷填槽映射: 命中该正则时直接填充对应的 Core/Peripheral 槽位
    # 枚举值必须严格属于目标 Frame 定义的 core_elements 合法枚举集合
    quick_fill:
      Conflict_Type: "<CORE_ENUM_VALUE>"
      Target_Component: "<CORE_ENUM_VALUE>"

    # [list[dict], 可选] 上下文共现覆写规则: 当同时命中特定低区分度修饰词时，修正默认填槽
    context_overrides:
      - # [list[str]] 需在 noise_pool.yaml 中注册的低区分度上下文修饰词列表 (满足任一即触发)
        any_low_patterns:
          - "<CONTEXT_LOW_TOKEN>"
        # [dict] 命中上述上下文后覆写的槽位键值对
        fill:
          Conflict_Type: "<OVERRIDDEN_CORE_ENUM>"
"""

_CO_OCCURRENCE_TEMPLATE = """# ==============================================================================
# [模板文件] 共现降级路由增量提案契约 (运行时引擎与合入脚本自动跳过 "_" 开头的文件)
# 正式生成文件命名规范: co_occurrence__<6位哈希>.yaml
# 适用场景: 当日志中不存在单一高区分度指纹，但某多义报错与特定上下文词元组合出现可唯一锁定大类时使用
# ==============================================================================

# ------------------------------------------------------------------------------
# 1. 演化生命周期元数据 (合入 corpora/20_wiki/co_occurrence.yaml 时自动剥离)
# ------------------------------------------------------------------------------
evolution_meta:
  # [str] 提案全局唯一标识，严格等于文件名主干 (co_occurrence__<sig>)
  proposal_id: "co_occurrence__<sig>"

  # [enum] 生命周期状态: debug | release | merged | rejected
  stage: "{stage}"

  # [enum] 固定为 append_co_occurrence，表示向全局共现路由表追加组合规则
  proposal_type: "append_co_occurrence"

  # [str] 固定指向正式共现路由表相对路径
  target_relpath: "co_occurrence.yaml"

  # [float, 0.0~1.0] 规则可信度评分 (debug <= 0.50; release >= 0.85)
  confidence: 0.45

  # [int] 累计命中该共现组合的未知日志样本数
  sample_size: 1

  # [ISO-8601 str] 首次创建时间
  created_at: "YYYY-MM-DDTHH:MM:SSZ"

  # [ISO-8601 str] 最近更新时间
  updated_at: "YYYY-MM-DDTHH:MM:SSZ"

  # [dict | null] 离线受控批验证报告摘要
  verification_report: null

# ------------------------------------------------------------------------------
# 2. 共现路由规则载荷 (与 corpora/20_wiki/co_occurrence.yaml 1:1 Schema 同构)
# ------------------------------------------------------------------------------
co_occurrence_routes:
  - # [str] 共现规则唯一 ID，建议以 co_auto_ 为前缀
    id: "co_auto_<descriptive_name>"

    # [list[regex str]] 核心多义低区分度词元列表 (命中任一即可)
    # 形式化约束 (约束2/10): 列表中每一项必须已在 noise_pool.yaml 中注册
    ambiguous_patterns:
      - "<AMBIGUOUS_LOW_TOKEN>"

    # [list[regex str]] 伴随上下文低区分度词元列表 (命中任一即可，与 ambiguous_patterns 构成逻辑 AND 组合)
    # 形式化约束 (约束2/10): 列表中每一项必须已在 noise_pool.yaml 中注册
    context_any_patterns:
      - "<CONTEXT_LOW_TOKEN>"

    # [str] 组合命中后跳转激活的目标问题大类 ID (必须对应 issues_categorize/ 下已存在的 frame_id)
    target_frame: "<TARGET_FRAME_ID>"

    # [dict] 跳转激活目标大类后，默认填充的 Core 必填根因槽位值
    default_core_fill:
      Conflict_Type: "<CORE_ENUM_VALUE>"
      Target_Component: "<CORE_ENUM_VALUE>"

    # [str] 该共现组合背后的物理故障机理说明 (供人工审批可读性核验)
    description: "<自动归纳的共现降级路由规则物理机理说明>"
"""

_EVIDENCE_TEMPLATE = """{
  "_schema_doc": {
    "_purpose": "伴随原始错误窗口存证文件，与同名 .yaml 提案一一对应，仅流转于 10_inbox 内部，不合入 20_wiki",
    "proposal_id": "[str] 关联的提案唯一ID，与同名 .yaml 文件名主干严格一致 (<target_stem>__<sig>)",
    "pattern_signature": "[str] 提案正则归一化后的6位短哈希指纹，用于在线同簇样本自动归并",
    "samples": "[list[object]] 触发该提案的真实历史 CI 失败日志切片集合 (上限保留20条典型样本，供离线回放)",
    "samples[].job_name": "[str] 触发未知兜底的 CI 构建/测试任务名称",
    "samples[].captured_at": "[ISO-8601 str] 在线分诊捕获该样本的 UTC 时间戳",
    "samples[].windows_text": "[str] 经阶段1错误锚点(±10行)切片并区间合并后的高信噪比日志上下文",
    "samples[].hit_low_tokens": "[list[str]] 在该窗口中同步命中的全局低区分度噪声词元列表",
    "samples[].llm_predicted_core": "[dict] 在线 LLM 兜底推演时给出的 Core 槽位预测值 (作为离线正向召回比对基准)",
    "sandbox_verification": "[object] 离线受控环境批验证审计结果 (debug 阶段全为 null，晋升 release 时由验证器回填)",
    "sandbox_verification.verified_at": "[ISO-8601 str | null] 离线批验证执行时间",
    "sandbox_verification.positive_recall_rate": "[float | null] 正向召回率: 挂载提案后对本文件 samples 的命中激活比例 (要求 >= 0.90)",
    "sandbox_verification.golden_set_regression_drift": "[float | null] 负向退化率: 挂载提案后对历史黄金测试集已有分类的篡改比例 (要求严格 == 0.0)",
    "sandbox_verification.formal_lint_passed": "[bool | null] 是否通过 TaxonomyLoader 形式化不变量静态校验 (单射性/互斥性/无环性)"
  },
  "proposal_id": "<target_stem>__<sig>",
  "pattern_signature": "<sig>",
  "samples": [
    {
      "job_name": "<ci_job_name>",
      "captured_at": "YYYY-MM-DDTHH:MM:SSZ",
      "windows_text": "<±10行合并后的错误锚点窗口切片>",
      "hit_low_tokens": [
        "<命中低区分度词元>"
      ],
      "llm_predicted_core": {
        "Conflict_Type": "<CORE_ENUM_VALUE>",
        "Target_Component": "<CORE_ENUM_VALUE>"
      }
    }
  ],
  "sandbox_verification": {
    "verified_at": null,
    "positive_recall_rate": null,
    "golden_set_regression_drift": null,
    "formal_lint_passed": null
  }
}
"""


def init_inbox_tree(base_dir: str | Path = _DEFAULT_BASE) -> Path:
    """初始化 10_inbox 四阶段全对称目录树，并在每个子目录下写入带全量字段注释的标准模板文件"""
    root = Path(base_dir).resolve()
    for stage in _STAGES:
        stage_label = stage.split("/")[-1]
        buckets = {
            "issues_categorize": ("_template.yaml", _ISSUE_TEMPLATE.format(stage=stage_label)),
            "co_occurrence": ("_template.yaml", _CO_OCCURRENCE_TEMPLATE.format(stage=stage_label)),
            "evidence": ("_template.json", _EVIDENCE_TEMPLATE),
        }
        for bucket, (tpl_name, content) in buckets.items():
            target_dir = root / stage / bucket
            target_dir.mkdir(parents=True, exist_ok=True)
            (target_dir / tpl_name).write_text(content, encoding="utf-8")
    return root


if __name__ == "__main__":
    target_dir = sys.argv[1] if len(sys.argv) > 1 else _DEFAULT_BASE
    created_root = init_inbox_tree(target_dir)
    print(f"[OK] 已生成 10_inbox 目录结构与带字段注释的模板文件: {created_root}")
