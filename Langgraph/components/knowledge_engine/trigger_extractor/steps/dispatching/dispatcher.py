import uuid
from trigger_extractor.domain.models import TargetLU, ExtractionTask

class DirectTaskDispatcher:
    """默认本地实现：校验单个目标词跨度并封装为隔离任务对象"""
    def dispatch(self, sentence: str, target: TargetLU) -> ExtractionTask:
        for span in target.spans:
            span.extract_from(sentence)
        return ExtractionTask(
            task_id=f"task_{uuid.uuid4().hex[:8]}",
            sentence=sentence,
            target=target,
        )
