import re
import json
from collections import defaultdict
import spacy

# ================= 配置区域 =================
INPUT_TEMPLATES = "universal_templates.txt"  # 阶段一生成的模板文件（格式：频次\t模板）
OUTPUT_LU_JSON = "candidate_lus.json"        # 输出结构化候选 LU 池（供阶段三聚类）
OUTPUT_LU_TSV = "candidate_lus.tsv"          # 输出易读表格（方便人工审阅）
MIN_FREQ = 5                                 # 最小加权出现频次阈值
# ===========================================

# 过滤无实际事件语义的通用轻动词/助动词/占位词
STOP_LEMMAS = {
    "be", "have", "do", "entity", "use", "get", "set", "make", "go",
    "see", "try", "let", "need", "want", "seem", "become", "show", "give"
}

def load_weighted_templates(filepath: str) -> list[tuple[int, str]]:
    items = []
    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            parts = line.strip().split("\t", 1)
            if len(parts) == 2:
                freq = int(parts[0])
                tpl = parts[1].strip()
                items.append((freq, tpl))
    return items

def extract_lus_from_doc(doc) -> list[tuple[str, str]]:
    """
    从单条句法树中提取候选 (LU_Name, 类型标签)
    严格对齐 FrameNet 核心原则：核心动词、事件名词、表语形容词、多词短语(MWE)
    """
    candidates = []
    consumed_indices = set()  # 记录已被合并进 MWE 的 token 下标，避免重复计数

    # 1. 优先识别多词短语 (MWE)：短语动词 (prt) 与 高频固定动宾搭配 (dobj)
    for token in doc:
        if token.text.lower() == "entity":
            continue

        # 1a. 短语动词，如 shut down, time out, clean up
        if token.pos_ == "VERB":
            prt_children = [c for c in token.children if c.dep_ == "prt"]
            if prt_children:
                prt = prt_children[0]
                mwe_lemma = f"{token.lemma_.lower()} {prt.lemma_.lower()}.v"
                candidates.append((mwe_lemma, "MWE_PhrasalVerb"))
                consumed_indices.add(token.i)
                consumed_indices.add(prt.i)
                continue

            # 1b. 固定动宾搭配（轻动词/动作动词 + 抽象事件名词），如 throw exception, obtain lock
            dobj_children = [
                c for c in token.children
                if c.dep_ == "dobj" and c.pos_ == "NOUN" and c.text.lower() != "entity"
            ]
            if dobj_children and token.lemma_.lower() in {"throw", "raise", "obtain", "release", "pass", "fail", "trigger"}:
                obj = dobj_children[0]
                if len(obj.lemma_) >= 3:
                    mwe_lemma = f"{token.lemma_.lower()} {obj.lemma_.lower()}.v"
                    candidates.append((mwe_lemma, "MWE_VerbObj"))
                    consumed_indices.add(token.i)
                    consumed_indices.add(obj.i)

    # 2. 提取单词候选词元
    for token in doc:
        if token.i in consumed_indices or token.text.lower() == "entity":
            continue

        lemma = token.lemma_.lower().strip()
        if not re.fullmatch(r"[a-z]{3,}", lemma) or lemma in STOP_LEMMAS:
            continue

        # 2a. 核心动词（ROOT 或 核心谓语动词）
        if token.pos_ == "VERB" and token.dep_ in {"ROOT", "xcomp", "ccomp", "advcl", "acl", "conj"}:
            candidates.append((f"{lemma}.v", "Core_Verb"))

        # 2b. 事件名词（作主语、宾语或介词宾语的动作/状态名词）
        elif token.pos_ == "NOUN" and token.dep_ in {"ROOT", "nsubj", "nsubjpass", "dobj", "pobj"}:
            # 倾向保留具有事件/状态后缀或领域动作特征的名词
            if lemma.endswith(("tion", "ment", "ure", "ance", "ence", "ing", "or", "lock", "error", "status", "timeout")):
                candidates.append((f"{lemma}.n", "Event_Noun"))

        # 2c. 状态形容词（表语形容词 acomp 或 补足语）
        elif token.pos_ == "ADJ" and token.dep_ in {"acomp", "ROOT", "oprd"}:
            candidates.append((f"{lemma}.a", "State_Adj"))

    return candidates

def run_lu_extraction():
    templates = load_weighted_templates(INPUT_TEMPLATES)
    print(f"加载 {len(templates)} 条清洗后模板，正在加载 spaCy 句法模型...")
    nlp = spacy.load("en_core_web_sm", disable=["ner"])

    # 统计每个候选 LU 的加权总频次、句法类型及例句
    lu_stats = defaultdict(lambda: {"freq": 0, "category": "", "examples": []})

    for freq, tpl in templates:
        # 将占位符 <PATH>/<NUM>/<*> 统一替换为句法中性名词 "entity"，保证依存树不断裂
        probe_sentence = re.sub(r"<[A-Z_*]+>", "entity", tpl)
        doc = nlp(probe_sentence)

        extracted = extract_lus_from_doc(doc)
        for lu_name, category in extracted:
            lu_stats[lu_name]["freq"] += freq
            lu_stats[lu_name]["category"] = category
            if len(lu_stats[lu_name]["examples"]) < 5 and tpl not in lu_stats[lu_name]["examples"]:
                lu_stats[lu_name]["examples"].append(tpl)

    # 3. 频次过滤（保留总出现频次 >= MIN_FREQ 的候选 LU）
    filtered_lus = {
        lu: data for lu, data in lu_stats.items()
        if data["freq"] >= MIN_FREQ
    }

    sorted_lus = sorted(filtered_lus.items(), key=lambda x: x[1]["freq"], reverse=True)

    # 导出 JSON（供阶段三聚类使用）
    output_records = []
    for lu_name, data in sorted_lus:
        output_records.append({
            "lu": lu_name,
            "category": data["category"],
            "weighted_freq": data["freq"],
            "examples": data["examples"]
        })

    with open(OUTPUT_LU_JSON, "w", encoding="utf-8") as fjson:
        json.dump(output_records, fjson, ensure_ascii=False, indent=2)

    # 导出 TSV（方便 Excel 或文本直接审阅）
    with open(OUTPUT_LU_TSV, "w", encoding="utf-8") as ftsv:
        ftsv.write("LU\tCategory\tWeighted_Freq\tSample_Templates\n")
        for item in output_records:
            samples = " | ".join(item["examples"][:3])
            ftsv.write(f"{item['lu']}\t{item['category']}\t{item['weighted_freq']}\t{samples}\n")

    print("\n================ 阶段二：候选 LU 提取报告 ================")
    print(f"原始识别候选词元数 : {len(lu_stats):,}")
    print(f"频次过滤后保留数   : {len(sorted_lus):,} (阈值 >= {MIN_FREQ})")
    print(f"结果已保存至       : {OUTPUT_LU_JSON} 和 {OUTPUT_LU_TSV}")
    print("\n前 25 个最高频候选 LU 预览：")
    for item in output_records[:25]:
        print(f"  [{item['weighted_freq']:>5}] {item['lu']:<22} ({item['category']:<15}) -> {item['examples'][0]}")

if __name__ == "__main__":
    run_lu_extraction()
