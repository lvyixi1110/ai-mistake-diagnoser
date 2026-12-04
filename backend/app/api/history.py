from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from app.core.errors import error_body
from app.models import db

router = APIRouter(tags=["history"])


@router.get("/history")
def list_history(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> dict:
    items, total = db.list_diagnoses(page, page_size)
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/history/{diagnosis_id}")
def get_history(diagnosis_id: str):
    payload = db.get_diagnosis(diagnosis_id)
    if not payload:
        return JSONResponse(
            status_code=404,
            content=error_body("unknown", "NOT_FOUND", "该错题记录不存在或已删除。", False),
        )
    return payload


@router.delete("/history/{diagnosis_id}", status_code=204)
def delete_history(diagnosis_id: str):
    if not db.soft_delete(diagnosis_id):
        return JSONResponse(
            status_code=404,
            content=error_body("unknown", "NOT_FOUND", "该错题记录不存在或已删除。", False),
        )
    return None


@router.get("/report/summary")
def report_summary() -> dict:
    return db.summary()
