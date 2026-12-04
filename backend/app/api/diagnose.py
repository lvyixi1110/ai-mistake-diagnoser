from fastapi import APIRouter

from app.core.config import get_settings
from app.models import db
from app.schemas.diagnosis import DiagnoseRequest, DiagnoseResponse
from app.services import diagnosis as diagnosis_service

router = APIRouter(tags=["diagnose"])


@router.post("/diagnose", response_model=DiagnoseResponse)
def create_diagnosis(req: DiagnoseRequest) -> DiagnoseResponse:
    """提交原题 + 错解，返回诊断结果。

    同一 request_id 在 TTL 内重复提交返回同一结果（幂等，见契约 §1）。
    """
    settings = get_settings()
    cached = db.find_by_request_id(req.request_id, settings.idempotency_ttl_seconds)
    if cached:
        # 不覆盖 meta.fake_mode：它记录的是这条结果「生产时」的来源，
        # 不是「现在」有没有配密钥。覆盖它会让演示数据假装成真实结果。
        return DiagnoseResponse(**cached)

    result = diagnosis_service.diagnose(req)
    db.save_diagnosis(result.model_dump(), req.question.text, req.student_answer.text)
    return result
