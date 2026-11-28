"""孔号取证回执接口。

- 报告提交校核后，校核员与编写人通过这里查询取证回执；
- 退回重办的请求，编写人可直接用原取证单号查询退回原因和待处理项；
- 固定路径必须在通用资源路由 ``/api/{module}`` 之前注册。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.evidence_store import evidence_store
from app.services.errors import DomainError
from app.services.survey_report import SurveyReportService

router = APIRouter(prefix="/api/evidence", tags=["孔号取证回执"])


class ReviewReplyPayload(BaseModel):
    报告记录id: int
    取证单号: str | None = None


@router.get("")
def list_receipts() -> dict[str, Any]:
    receipts = evidence_store.list_all()
    return {"items": receipts, "total": len(receipts)}


@router.get("/{receipt_no}")
def get_receipt(receipt_no: str) -> dict[str, Any]:
    receipt = evidence_store.get(receipt_no)
    if receipt is None:
        raise HTTPException(status_code=404, detail=f"取证回执{receipt_no}不存在")
    return receipt


@router.post("/review-reply")
def review_reply(payload: ReviewReplyPayload) -> dict[str, Any]:
    """校核员回到原申请继续办理：按取证回执当前材料重新核实。"""
    service = SurveyReportService()
    try:
        entry, message = service.run_action(
            payload.报告记录id,
            "校核回复",
            {"取证单号": payload.取证单号} if payload.取证单号 else {},
        )
    except DomainError as exc:
        return {"ok": False, "message": str(exc), "entry": None, "receipt": None}
    receipt_no = payload.取证单号 or (entry or {}).get("关联取证单号")
    receipt = evidence_store.get(str(receipt_no)) if receipt_no else None
    return {
        "ok": entry is not None,
        "message": message,
        "entry": entry,
        "receipt": receipt,
    }
