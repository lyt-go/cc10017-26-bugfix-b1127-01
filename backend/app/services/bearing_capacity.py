"""承载力分析领域服务。

业务要点：
- 分析对象可能是一整段文字并同时提到多口孔（主孔 + 辅助对照孔），
  孔号识别统一走 :mod:`app.borehole_id`，禁止再用子串包含判断归属；
- 同一份分析不得因孔号前缀相近（ZK-A1 / ZK-A10）被登记成两条独立实测结论；
- “复核通过”即分析员对主孔的签认，作为报告校核取证的必要条件之一。
"""
from __future__ import annotations

from typing import Any

from app.borehole_id import identify_boreholes
from app.services.base import BaseModuleService
from app.services.errors import DomainError
from app.store import store


class BearingCapacityService(BaseModuleService):
    MODULE = "bearing_capacity"
    ENTITY = "分析结果"
    LIST_FIELDS = ["分析对象", "持力层深度(m)", "承载力特征值(kPa)", "变形模量(MPa)", "分析依据", "分析人", "分析日期", "备注说明"]
    REQUIRED_FIELDS = ["分析对象", "持力层深度(m)", "承载力特征值(kPa)"]
    STATUS_ORDER = ["待分析", "分析中", "已提交", "已复核"]
    ACTION_RULES = {"开始分析": "分析中", "提交结果": "已提交", "复核通过": "已复核"}
    NEGATIVE_ACTIONS = []

    @staticmethod
    def _signature(row: dict[str, Any]) -> tuple[tuple[str, ...], str, str]:
        identification = identify_boreholes(row.get("分析对象", ""))
        return (
            tuple(identification["codes"]),
            str(row.get("持力层深度(m)", "")).strip(),
            str(row.get("承载力特征值(kPa)", "")).strip(),
        )

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing

        identification = identify_boreholes(values.get("分析对象"))
        rows = store.rows(self.MODULE)
        new_signature = (
            tuple(identification["codes"]),
            str(values.get("持力层深度(m)", "")).strip(),
            str(values.get("承载力特征值(kPa)", "")).strip(),
        )
        for row in rows:
            if self._signature(row) == new_signature and new_signature[0]:
                raise DomainError(
                    f"分析对象{identification['codes'][0]}的同项承载力分析已登记"
                    f"（记录 {row.get('id')}），不得按相近孔号前缀重复登记实测结论"
                )

        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        # 识别结果作为取证字段附在记录上；原始“分析对象”文字完整留存。
        entry["识别孔号"] = identification["codes"]
        entry["主孔孔号"] = identification["primary_code"]
        entry["对照孔号"] = identification["reference_codes"]
        entry["主孔是否确认"] = not identification["unconfirmed"]
        entry["分析签认"] = False
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []

    def run_action(
        self,
        entry_id: int,
        action: str,
        params: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        entry, message = super().run_action(entry_id, action)
        if entry is not None and action == "复核通过":
            # 复核通过即分析员对主孔承载力结论的正式签认。
            entry["分析签认"] = True
            entry["签认主孔"] = entry.get("主孔孔号")
        return entry, message
