"""孔号取证回执内存仓库。

勘察报告提交校核时必须关联一份孔号取证回执，回执负责回答三件事：

1. 报告正式采用的主孔是哪一口（主孔登记核实结果）；
2. 主孔登记是否属于本项目（归属判定，外工程孔拒绝作为承载力依据）；
3. 分析员是否已对该主孔签认（分析签认）。

回执状态：
  处理中   取证请求已送达校核员，等待主孔登记或分析签认补齐；
  可办理   主孔登记在本项目内且分析已签认，可沿用原校核请求继续办理；
  退回重办 主孔无法确认、归属不属于本项目或同号分析未签认，编写人需重新交件，
           可凭原取证单号查询退回原因与待处理项。
"""
from __future__ import annotations

from datetime import date
from typing import Any

# 回执状态
STATUS_PROCESSING = "处理中"
STATUS_APPROVED = "可办理"
STATUS_REJECTED = "退回重办"

EVIDENCE_STATUSES = (STATUS_PROCESSING, STATUS_APPROVED, STATUS_REJECTED)


class EvidenceStore:
    def __init__(self) -> None:
        self._receipts: list[dict[str, Any]] = []
        self._seq = 0

    def _next_no(self) -> str:
        self._seq += 1
        return f"QZ-{self._seq:04d}"

    def create(
        self,
        *,
        project_id: str,
        report_id: int,
        analysis_id: int,
        identification: dict[str, Any],
    ) -> dict[str, Any]:
        """登记一份新的取证回执；同一报告对同一分析重复发起时返回已有在办回执。

        返回仓库内部的同一对象，服务层在核实过程中对回执的更新才能落库；
        只读场景请通过 :meth:`list_all` 获取副本。
        """
        for receipt in self._receipts:
            if (
                receipt["报告记录id"] == report_id
                and receipt["分析记录id"] == analysis_id
                and receipt["状态"] == STATUS_PROCESSING
            ):
                return receipt

        primary = identification.get("primary_code")
        receipt = {
            "取证单号": self._next_no(),
            "所属项目": project_id,
            "报告记录id": report_id,
            "分析记录id": analysis_id,
            "申请日期": date.today().isoformat(),
            "识别孔号": list(identification.get("codes", [])),
            "对照孔号": list(identification.get("reference_codes", [])),
            "主孔孔号": primary,
            "主孔是否确认": primary is not None,
            "主孔登记核实": "未登记",
            "主孔归属本项目": None,
            "分析签认": False,
            "状态": STATUS_PROCESSING,
            "退回原因": "",
            "待处理项": [],
            "办理记录": [
                f"{date.today().isoformat()} 取证请求已随校核申请送达校核员",
            ],
        }
        self._receipts.append(receipt)
        return receipt

    def list_all(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self._receipts]

    def get(self, receipt_no: str) -> dict[str, Any] | None:
        for receipt in self._receipts:
            if receipt["取证单号"] == receipt_no:
                return receipt
        return None

    def latest_for_report(self, report_id: int) -> dict[str, Any] | None:
        for receipt in reversed(self._receipts):
            if receipt["报告记录id"] == report_id:
                return receipt
        return None


evidence_store = EvidenceStore()
