from typing import List, Any
from trigger_extractor.domain.models import Token, CharSpan

class SpacySyntacticParser:
    """
    Step 1 真实解析器适配器：基于 spaCy 的句法依存与词法解析器
    满足 protocols.SyntacticParser 协议
    """
    def __init__(self, nlp_model: Any):
        """
        :param nlp_model: 外部注入的 spaCy Language 实例，例如 spacy.load("zh_core_web_sm")
        """
        self._nlp = nlp_model

    def parse(self, sentence: str) -> List[Token]:
        if not sentence or not sentence.strip():
            return []
        return self.parse_batch([sentence])[0]

    def parse_batch(self, sentences: List[str]) -> List[List[Token]]:
        """利用 spaCy nlp.pipe 进行多句批量推理，提升处理吞吐量"""
        if not sentences:
            return []

        results: List[List[Token]] = []
        for doc in self._nlp.pipe(sentences):
            tokens: List[Token] = []
            for tok in doc:
                # spaCy 中根节点的 head 指向自身 (tok.head.i == tok.i)，需转换为领域约定的 -1
                head_index = -1 if tok.head.i == tok.i else tok.head.i

                tokens.append(
                    Token(
                        index=tok.i,
                        text=tok.text,
                        pos=tok.pos_,  # spaCy 原生输出标准 UPOS (VERB, NOUN, ADJ, ADV, ADP 等)
                        span=CharSpan(start=tok.idx, end=tok.idx + len(tok.text)),
                        head_index=head_index,
                        dep_rel=tok.dep_,
                    )
                )
            results.append(tokens)

        return results
