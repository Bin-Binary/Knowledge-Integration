import re
from pathlib import Path
import spacy
from drain3 import TemplateMiner
from drain3.template_miner_config import TemplateMinerConfig
from drain3.masking import MaskingInstruction

# ================= 配置区域 =================
INPUT_LOG_PATH = "build.log"                  # 原始 12MB 日志路径
OUTPUT_CLEAN_TEMPLATES = "universal_templates.txt" # 最终保留的高质量 FrameNet 候选模板
OUTPUT_REJECTED_LOG = "rejected_samples.txt"  # 被过滤掉的样本（方便抽检是否有误杀）
# ===========================================

def build_universal_drain3() -> TemplateMiner:
    """配置仅包含全局通用实体掩码的 Drain3 解析器（不依赖任何特定业务规则）"""
    config = TemplateMinerConfig()
    config.drain_sim_th = 0.45      # 相似度阈值（0.4~0.5 适合异构构建/系统日志）
    config.drain_depth = 4          # 解析树深度
    config.drain_max_children = 100
    config.mask_prefix = "<"
    config.mask_suffix = ">"

    # 仅定义全球通用的技术实体类型
    config.masking_instructions = [
        MaskingInstruction(r'https?://[^\s\'\"]+', "URL"),
        MaskingInstruction(r'\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b', "IP"),
        MaskingInstruction(r'\b[0-9a-fA-F]{8,}\b', "HEX"),
        MaskingInstruction(r'(?:/[\w.-]+){2,}|\b[\w.-]+(?:/[\w.-]+){2,}', "PATH"),
        MaskingInstruction(r'\b\d{4}[-/]\d{2}[-/]\d{2}[T\s]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?\b', "TIME"),
        MaskingInstruction(r'\b\d+(?:\.\d+)*\b', "NUM"),
    ]
    return TemplateMiner(config=config)

def strip_leading_metadata(line: str) -> str:
    """通用前导剥离：仅去除行首时间戳、方括号日志级别及 Shell 跟踪符号 '+'"""
    # 剥离行首方括号块，如 [2026/12/07 ...] [INFO] [MODULE] :
    line = re.sub(r'^(?:\[[^\]]+\]\s*)+[:\-]?\s*', '', line)
    # 剥离嵌套时间戳，如 2026-12-07 09:05:16.123 1487 -
    line = re.sub(r'^\d{4}[-/]\d{2}[-/]\d{2}\s+\d{2}:\d{2}:\d{2}(?:\.\d+)?\s*(?:\d+\s*)?(?:\[[^\]]+\]\s*)*[:\-]?\s*', '', line)
    # 剥离 Shell trace 前导 '+' 或进度点号 '...'
    line = re.sub(r'^(?:\++|\.{3,})\s*', '', line)
    return line.strip()

def is_natural_language_dense(text: str) -> tuple[bool, str]:
    """
    第二层漏斗：统计语言学密度过滤（通用排除代码、编译参数、帮助文档、配置块）
    返回: (是否通过, 拒绝原因)
    """
    # 1. 排除 CLI Help 双栏排版特征（例如: "  --raw      generate the diff..."）
    if re.search(r'(?:^|\s)--?[a-zA-Z0-9_-]+(?:=\S+)?\s{3,}[a-zA-Z]', text):
        return False, "CLI_HELP_FORMAT"

    # 2. 排除环境变量或纯配置赋值（含 '=' 且无空格，或以 export/PATH 开头）
    if re.match(r'^(?:export\s+|local\s+)?[a-zA-Z_][a-zA-Z0-9_]*=', text):
        return False, "VAR_ASSIGNMENT"

    # 去掉占位符 <*> <PATH> <NUM> 等，仅评估自然语言骨架
    skeleton = re.sub(r'<[A-Z_]+>', ' ', text).strip()
    if len(skeleton) < 6:
        return False, "TOO_SHORT_SKELETON"

    # 3. 符号/字母比率检测（编译器 Flag、JSON、符号表符号率极高）
    alpha_chars = sum(c.isalpha() for c in skeleton)
    symbol_chars = sum(not c.isalnum() and not c.isspace() for c in skeleton)
    total_non_space = alpha_chars + symbol_chars + sum(c.isdigit() for c in skeleton)

    if total_non_space == 0 or (alpha_chars / total_non_space) < 0.55:
        return False, "LOW_ALPHA_RATIO"
    if (symbol_chars / total_non_space) > 0.25:
        return False, "HIGH_SYMBOL_NOISE"

    # 4. 超长无空格 Token 检测（残留的长路径、Base64、编译参数串）
    tokens = skeleton.split()
    if any(len(t) > 28 for t in tokens):
        return False, "ABNORMAL_LONG_TOKEN"

    # 5. 至少包含 2 个有效英文单词（长度 >= 2 的纯字母词）
    valid_words = [t for t in tokens if re.fullmatch(r'[a-zA-Z]{2,}', t)]
    if len(valid_words) < 2:
        return False, "INSUFFICIENT_WORDS"

    return True, "PASS"

def passes_syntactic_gatekeeper(nlp, template: str) -> tuple[bool, str]:
    """
    第三层漏斗：FrameNet 句法门控（利用 spaCy 验证是否具备事件谓词结构）
    """
    # 将 Drain3 占位符替换为通用名词占位词 "entity"，防止破坏句法树结构
    probe_text = re.sub(r'<[A-Z_]+>', 'entity', template)
    doc = nlp(probe_text)

    has_verb = False
    has_event_noun = False

    for token in doc:
        # 排除占位词本身
        if token.text.lower() == 'entity':
            continue
        # 检查是否存在有效动词（排除纯系动词孤立存在的情况，除非搭配形容词表语）
        if token.pos_ == 'VERB' and len(token.lemma_) >= 2:
            has_verb = True
        # 检查是否存在事件性名词/专有动作词（如 failure, error, verification, timeout）
        elif token.pos_ == 'NOUN' and token.dep_ in {'ROOT', 'nsubj', 'dobj', 'pobj'}:
            if len(token.lemma_) >= 3:
                has_event_noun = True

    if has_verb or has_event_noun:
        return True, "PASS"
    return False, "NO_PREDICATE_OR_EVENT"

def run_universal_pipeline(input_path: str):
    in_file = Path(input_path)
    if not in_file.exists():
        print(f"[错误] 找不到文件: {input_path}")
        return

    print("1/3 正在初始化 Drain3 解析器并流式聚类 12MB 日志...")
    miner = build_universal_drain3()
    raw_line_count = 0

    with open(in_file, 'r', encoding='utf-8', errors='replace') as fin:
        for line in fin:
            raw_line_count += 1
            cleaned_head = strip_leading_metadata(line)
            if cleaned_head:
                miner.add_log_message(cleaned_head)

    clusters = sorted(miner.drain.clusters, key=lambda c: c.size, reverse=True)
    print(f"    -> 原始 {raw_line_count:,} 行日志已自动归并为 {len(clusters):,} 个 Drain3 原始模板。")

    print("2/3 正在加载 spaCy 并执行密度过滤与句法门控...")
    nlp = spacy.load("en_core_web_sm", disable=["ner"]) # 禁用 NER 提升速度

    accepted = []
    rejected = []

    for cluster in clusters:
        tpl = cluster.get_template()
        count = cluster.size

        # 第二层：统计语言学密度过滤
        ok_dense, reason_dense = is_natural_language_dense(tpl)
        if not ok_dense:
            rejected.append((count, reason_dense, tpl))
            continue

        # 第三层：FrameNet 句法门控
        ok_syn, reason_syn = passes_syntactic_gatekeeper(nlp, tpl)
        if not ok_syn:
            rejected.append((count, reason_syn, tpl))
            continue

        accepted.append((count, tpl))

    # 保存通过筛选的高纯度模板
    with open(OUTPUT_CLEAN_TEMPLATES, 'w', encoding='utf-8') as fout:
        for count, tpl in accepted:
            fout.write(f"{count}\t{tpl}\n")

    # 保存被过滤的模板及原因（便于审计）
    with open(OUTPUT_REJECTED_LOG, 'w', encoding='utf-8') as frej:
        for count, reason, tpl in rejected:
            frej.write(f"[{reason:<22}] ({count:>5}) {tpl}\n")

    print("\n================ 通用清洗漏斗报告 ================")
    print(f"原始总行数       : {raw_line_count:,}")
    print(f"Drain3 聚类模板数: {len(clusters):,}")
    print(f"最终保留模板数   : {len(accepted):,} (覆盖日志 {sum(c for c, _ in accepted):,} 行)")
    print(f"拦截噪声模板数   : {len(rejected):,}")
    print(f"\n前 20 条高质量 FrameNet 候选模板预览：")
    for count, tpl in accepted[:20]:
        print(f"  [{count:>6}] {tpl}")

if __name__ == "__main__":
    run_universal_pipeline(INPUT_LOG_PATH)
