"""勘察报告领域服务。

报告提交校核时必须关联孔号取证回执（见 :mod:`app.evidence_store`），
校核接口围绕“正式采用的主孔”做三项核实：

1. 分析对象能否识别出唯一主孔（无法识别时保留原文，退回人工核查）；
2. 主孔是否已登记为**本项目受理**的钻孔（外工程孔拒绝作为承载力依据，
   辅助对照孔不能成为第二个正式结果）；
3. 分析员是否已对主孔承载力分析签认。

取证材料在校核处理期间补齐的，校核员可凭原取证单号再次执行“校核回复”，
系统判断能否沿用原请求继续办理；不满足受理条件的退回重办，
编写人凭原取证单号查询退回原因与待处理项。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.borehole_id import identify_boreholes
from app.evidence_store import (
    STATUS_APPROVED,
    STATUS_PROCESSING,
    STATUS_REJECTED,
    evidence_store,
)
from app.services.base import BaseModuleService
from app.services.errors import DomainError
from app.store import store

# 校核结论
VERDICT_APPROVED = "approved"
VERDICT_PROCESSING = "processing"
VERDICT_REJECTED = "rejected"


class SurveyReportService(BaseModuleService):
    MODULE = "survey_report"
    ENTITY = "报告编制"
    LIST_FIELDS = ["报告编号", "所属项目", "报告章节", "编写人", "校核人", "审定人", "报告状态", "备注说明"]
    REQUIRED_FIELDS = ["报告编号", "所属项目", "报告章节"]
    STATUS_ORDER = ["编写中", "待校核", "待审定", "已发布"]
    ACTION_RULES = {"提交校核": "待校核", "审定通过": "待审定", "批准发布": "已发布", "校核回复": "待校核"}
    NEGATIVE_ACTIONS = []

    # ------------------------------------------------------------------
    # 动作分派
    # ------------------------------------------------------------------
    def run_action(
        self,
        entry_id: int,
        action: str,
        params: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        if action == "提交校核":
            return self._submit_for_review(entry_id, params or {})
        if action == "校核回复":
            return self._review_reply(entry_id, params or {})
        return super().run_action(entry_id, action)

    # ------------------------------------------------------------------
    # 提交校核：发起孔号取证
    # ------------------------------------------------------------------
    def _submit_for_review(
        self,
        report_id: int,
        params: dict[str, Any],
    ) -> tuple[dict[str, Any], str]:
        report = store.find(self.MODULE, report_id)
        if report is None:
            raise DomainError(f"{self.ENTITY} {report_id} 不存在或已归档")

        analysis_id = params.get("分析记录id")
        try:
            analysis_id = int(analysis_id)
        except (TypeError, ValueError):
            raise DomainError("提交校核必须关联承载力分析记录（参数：分析记录id）")

        analysis = store.find("bearing_capacity", analysis_id)
        if analysis is None:
            raise DomainError(f"承载力分析记录 {analysis_id} 不存在，无法发起孔号取证")

        identification = identify_boreholes(analysis.get("分析对象", ""))
        receipt = evidence_store.create(
            project_id=str(report.get("所属项目", "")),
            report_id=report_id,
            analysis_id=analysis_id,
            identification=identification,
        )
        verdict = self._evaluate(receipt)
        report["status"] = "待校核"
        report["pending"] = True
        report["关联取证单号"] = receipt["取证单号"]

        if verdict == VERDICT_REJECTED:
            report["status"] = "编写中"
            report["pending"] = True
            message = (
                f"取证回执{receipt['取证单号']}退回重办：{receipt['退回原因']}，"
                "请整改后重新交件"
            )
        elif verdict == VERDICT_PROCESSING:
            message = (
                f"取证回执{receipt['取证单号']}已进入处理中，"
                f"待处理项：{'；'.join(receipt['待处理项'])}"
            )
        else:
            message = (
                f"取证回执{receipt['取证单号']}核实通过（主孔{receipt['主孔孔号']}），"
                "报告可进入校核"
            )
        report["取证回执"] = dict(receipt)
        return report, message

    # ------------------------------------------------------------------
    # 校核回复：凭原取证单号复核材料是否补齐
    # ------------------------------------------------------------------
    def _review_reply(
        self,
        report_id: int,
        params: dict[str, Any],
    ) -> tuple[dict[str, Any], str]:
        report = store.find(self.MODULE, report_id)
        if report is None:
            raise DomainError(f"{self.ENTITY} {report_id} 不存在或已归档")

        receipt_no = params.get("取证单号") or report.get("关联取证单号")
        receipt = (
            evidence_store.get(str(receipt_no))
            if receipt_no
            else evidence_store.latest_for_report(report_id)
        )
        if receipt is None:
            raise DomainError("该报告尚未发起孔号取证，请先执行“提交校核”")
        if receipt["报告记录id"] != report_id:
            raise DomainError(
                f"取证回执{receipt['取证单号']}不属于本报告，无法据此办理校核"
            )

        verdict = self._evaluate(receipt)
        report["关联取证单号"] = receipt["取证单号"]
        if verdict == VERDICT_REJECTED:
            report["status"] = "编写中"
            report["pending"] = True
            message = (
                f"取证回执{receipt['取证单号']}结论为退回重办：{receipt['退回原因']}；"
                f"待处理项：{'；'.join(receipt['待处理项']) or '无'}。"
                "可凭原取证单号查询详情，整改后重新交件"
            )
        elif verdict == VERDICT_PROCESSING:
            report["status"] = "待校核"
            report["pending"] = True
            message = (
                f"取证回执{receipt['取证单号']}仍在处理中，"
                f"待处理项：{'；'.join(receipt['待处理项'])}，暂不能完成校核"
            )
        else:
            report["status"] = "待校核"
            report["pending"] = True
            message = (
                f"取证回执{receipt['取证单号']}已满足受理条件，"
                f"正式采用主孔{receipt['主孔孔号']}，可沿用原校核请求继续办理，无需重新交件"
            )
        report["取证回执"] = dict(receipt)
        return report, message

    # ------------------------------------------------------------------
    # 取证核实：主孔确认 → 登记归属 → 分析签认
    # ------------------------------------------------------------------
    def _evaluate(self, receipt: dict[str, Any]) -> str:
        analysis = store.find("bearing_capacity", receipt["分析记录id"])
        if analysis is None:
            raise DomainError(
                f"取证回执{receipt['取证单号']}关联的承载力分析记录已不存在"
            )
        project_id = receipt["所属项目"]
        identification = identify_boreholes(analysis.get("分析对象", ""))
        receipt["识别孔号"] = identification["codes"]
        receipt["对照孔号"] = identification["reference_codes"]
        receipt["主孔孔号"] = identification["primary_code"]
        receipt["主孔是否确认"] = identification["primary_code"] is not None

        today = date.today().isoformat()
        pending: list[str] = []
        reject_reason = ""

        primary = identification["primary_code"]
        if primary is None:
            # 无法识别主孔：原文完整留存，允许人工核查，但本回执不能直接采用。
            receipt["主孔登记核实"] = "无法确认"
            receipt["主孔归属本项目"] = None
            reject_reason = (
                "分析对象未能识别唯一正式主孔"
                f"（识别孔号：{'、'.join(identification['codes']) or '无'}），"
                "需人工核查原始依据并重新交件"
            )
            pending.append("人工核查分析原始依据，确认正式主孔后重新提交校核")
        else:
            borehole = next(
                (
                    row
                    for row in store.rows("borehole_record")
                    if row.get("钻孔编号") == primary
                ),
                None,
            )
            if borehole is None:
                receipt["主孔登记核实"] = "未登记"
                receipt["主孔归属本项目"] = None
                pending.append(f"主孔{primary}尚未登记钻孔档案，需补登主孔")
            elif borehole.get("所属项目") != project_id:
                # 归属判定：外工程孔拒绝作为本工程承载力依据。
                receipt["主孔登记核实"] = "已登记"
                receipt["主孔归属本项目"] = False
                reject_reason = (
                    f"主孔{primary}归属项目{borehole.get('所属项目')}，"
                    f"不属于本项目{project_id}，拒绝作为本工程承载力依据"
                )
                pending.append(
                    f"撤销对{primary}的引用，改用本项目受理主孔的承载力分析后重新交件"
                )
            else:
                receipt["主孔登记核实"] = "已登记"
                receipt["主孔归属本项目"] = True

        signed = bool(analysis.get("分析签认"))
        receipt["分析签认"] = signed
        # 主孔都无法确认时，签认已无从谈起，只保留人工核查待办。
        if primary is not None and not signed:
            pending.append(f"分析员尚未对主孔{primary}承载力分析签认（需复核通过）")

        receipt["待处理项"] = pending
        if reject_reason:
            receipt["状态"] = STATUS_REJECTED
            receipt["退回原因"] = reject_reason
            receipt["办理记录"].append(f"{today} 校核回复：{reject_reason}")
            return VERDICT_REJECTED
        if pending:
            receipt["状态"] = STATUS_PROCESSING
            receipt["退回原因"] = ""
            receipt["办理记录"].append(
                f"{today} 校核回复：材料未齐，待处理项 {'；'.join(pending)}"
            )
            return VERDICT_PROCESSING

        receipt["状态"] = STATUS_APPROVED
        receipt["退回原因"] = ""
        receipt["办理记录"].append(
            f"{today} 校核回复：主孔{primary}登记归属本项目且分析已签认，准予沿用原请求办理"
        )
        return VERDICT_APPROVED
