from typing import List, Callable, Any
from trigger_extractor.domain.models import Token, CharSpan
from trigger_extractor.domain.protocols import SyntacticParser

class HanLPSyntacticParser(SyntacticParser):
    """
    基于 HanLP 2.x MTL 的句法依存与词法解析器
    
    """
    # 将 CTB (Penn Chinese Treebank) 词性标签归一化为通用 UPOS 标签，与白名单对齐
    _CTB_TO_UPOS = {
        "VV": "VERB", "VC": "AUX", "VE": "VERB", "VA": "ADJ",
        "NN": "NOUN", "NR": "PROPN", "NT": "NOUN",
        "JJ": "ADJ",
        "AD": "ADV",
        "P": "ADP",      # 介词：用、在
        "DEG": "PART", "DEC": "PART", "DER": "PART", "DEV": "PART", "AS": "PART", "SP": "PART", "MSP": "PART", # 助词：的、了、着
        "CC": "CCONJ", "CS": "SCONJ", # 连词：以、和
        "PN": "PRON",    # 代词：它
        "PU": "PUNCT",   # 标点
        "CD": "NUM", "OD": "NUM", "M": "NOUN",
    }

    def __init__(self, mtl_pipeline: Callable[..., Any]):
        self._mtl = mtl_pipeline

    def parse(self, sentence: str) -> List[Token]:
        if not sentence or not sentence.strip():
            return []
        return self.parse_batch([sentence])[0]

    def parse_batch(self, sentences: List[str]) -> List[List[Token]]:
        """支持多句批量推理，大幅提升吞吐量"""
        if not sentences:
            return []

        # 显式指定细粒度分词(tok/fine) + 词性(pos/ctb) + 依存句法(dep)
        doc = self._mtl(sentences, tasks=["tok/fine", "pos/ctb", "dep"])
        all_words: List[List[str]] = doc["tok/fine"]
        all_pos: List[List[str]] = doc["pos/ctb"]
        all_deps: List[List[tuple]] = doc["dep"]

        results: List[List[Token]] = []
        for sentence, words, pos_tags, deps in zip(sentences, all_words, all_pos, all_deps):
            tokens: List[Token] = []
            cursor = 0
            for idx, (word, raw_pos, (head_1_based, dep_rel)) in enumerate(zip(words, pos_tags, deps)):
                start = sentence.find(word, cursor)
                if start == -1:
                    raise ValueError(f"分词 '{word}' 无法在原句游标 {cursor} 后对齐: {sentence}")
                end = start + len(word)
                cursor = end

                tokens.append(
                    Token(
                        index=idx,
                        text=word,
                        pos=self._CTB_TO_UPOS.get(raw_pos, raw_pos),
                        span=CharSpan(start=start, end=end),
                        head_index=head_1_based - 1,  # 转换为 0-based (-1 代表 ROOT)
                        dep_rel=dep_rel,
                    )
                )
            results.append(tokens)

        return results
