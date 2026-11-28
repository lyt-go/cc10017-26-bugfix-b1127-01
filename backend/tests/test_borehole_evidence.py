"""孔号取证与承载力主孔识别的端到端业务测试。

业务剧本：
- 旧分析同段文字提到两口孔，ZK-A1 为辅助对照孔，正式主孔 ZK-A10 最初未登记；
- 修复后跨模块链路不得再因前缀相近（ZK-A1 / ZK-A10）把同一份分析重复计入；
- 报告发起孔号取证、提交校核；主孔登记与分析签认在校核处理期间补齐后，
  校核员凭原取证单号继续办理，无需重新交件；
- 主孔归属不属于本项目时拒绝作为承载力依据；无法识别主孔时保留原文退回人工核查。
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.borehole_id import identify_boreholes
from app.evidence_store import evidence_store
from app.main import app
from app.store import store

client = TestClient(app)


@pytest.fixture(autouse=True)
def isolate_memory_store():
    """每个用例前后把内存仓库恢复到种子状态，保证孔号登记互不串扰。"""
    backup = {
        key: [dict(row) for row in rows]
        for key, rows in store._tables.items()
    }
    evidence_store._receipts.clear()
    evidence_store._seq = 0
    yield
    for key, rows in backup.items():
        store._tables[key] = [dict(row) for row in rows]
    evidence_store._receipts.clear()
    evidence_store._seq = 0
PROJ_A = "PROJ-0001"
ANALYSIS_TEXT = "ZK-A10桩基（以ZK-A1为对照孔），主孔ZK-A10采用强风化花岗岩持力层"


def _create_zk_a10_analysis() -> dict:
    """登记 ZK-A10 主孔的承载力分析（ZK-A10 此刻尚未登记钻孔）。"""
    resp = client.post("/api/bearing_capacity", json={
        "values": {
            "分析对象": ANALYSIS_TEXT,
            "持力层深度(m)": "28.0",
            "承载力特征值(kPa)": "2600",
            "变形模量(MPa)": "36",
            "分析依据": "JGJ94+强风化花岗岩原位测试",
            "分析人": "张工",
            "分析日期": "2026-11-20",
            "备注说明": "ZK-A1为辅助对照孔，原始描述完整留存",
        }
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True, body["message"]
    return body["entry"]


def _create_report() -> dict:
    resp = client.post("/api/survey_report", json={
        "values": {
            "报告编号": "BG-PROJ-0001-补",
            "所属项目": PROJ_A,
            "报告章节": "第6章 桩基承载力评价",
            "编写人": "张工",
            "校核人": "校核员",
            "审定人": "",
            "报告状态": "编写中",
            "备注说明": "引用ZK-A10主孔承载力",
        }
    })
    body = resp.json()
    assert body["ok"] is True
    return body["entry"]


def _register_zk_a10(project_id: str = PROJ_A) -> dict:
    resp = client.post("/api/borehole_record", json={
        "values": {
            "钻孔编号": "ZK-A10",
            "所属项目": project_id,
            "钻孔深度(m)": "46.0",
            "孔口标高(m)": "12.40",
            "地下水水位(m)": "3.10",
            "钻探日期": "2026-11-22",
            "钻机型号": "XY-4",
            "备注说明": "补登的正式主孔",
        }
    })
    body = resp.json()
    assert body["ok"] is True, body["message"]
    return body["entry"]


class TestBoreholeIdentification:
    def test_prefix_codes_are_distinct_tokens(self):
        result = identify_boreholes("ZK-A10桩基（对照孔ZK-A1）")
        assert result["codes"] == ["ZK-A10", "ZK-A1"]
        assert result["primary_code"] == "ZK-A10"
        assert result["reference_codes"] == ["ZK-A1"]
        assert result["unconfirmed"] is False

    def test_plain_analysis_keeps_single_primary(self):
        result = identify_boreholes("ZK-A1桩基")
        assert result["codes"] == ["ZK-A1"]
        assert result["primary_code"] == "ZK-A1"
        assert result["reference_codes"] == []

    def test_ambiguous_text_remains_unconfirmed_for_manual_review(self):
        result = identify_boreholes("场地ZK-A1与ZK-A10对比分析")
        assert result["primary_code"] is None
        assert result["unconfirmed"] is True
        # 原始文字完整留存，供人工核查原始依据。
        assert result["raw_text"] == "场地ZK-A1与ZK-A10对比分析"


class TestBearingCapacityRegistration:
    def test_analysis_records_primary_and_reference_holes(self):
        entry = _create_zk_a10_analysis()
        assert entry["识别孔号"] == ["ZK-A10", "ZK-A1"]
        assert entry["主孔孔号"] == "ZK-A10"
        assert entry["对照孔号"] == ["ZK-A1"]
        assert entry["分析签认"] is False
        # 原始描述完整留存。
        assert "ZK-A1为对照孔" in entry["分析对象"]

    def test_same_analysis_cannot_be_duplicated_via_similar_prefix(self):
        _create_zk_a10_analysis()
        resp = client.post("/api/bearing_capacity", json={
            "values": {
                "分析对象": ANALYSIS_TEXT,
                "持力层深度(m)": "28.0",
                "承载力特征值(kPa)": "2600",
            }
        })
        body = resp.json()
        assert body["ok"] is False
        assert "重复登记" in body["message"]

    def test_distinct_hole_analysis_is_not_treated_as_duplicate(self):
        _create_zk_a10_analysis()
        resp = client.post("/api/bearing_capacity", json={
            "values": {
                "分析对象": "ZK-A1桩基",
                "持力层深度(m)": "28.0",
                "承载力特征值(kPa)": "2600",
            }
        })
        # 孔号不同，即使特征值相同也属于两个对象，不能误判为重复。
        assert resp.json()["ok"] is True

    def test_substring_match_no_longer_credits_prefix_borehole(self):
        """根因回归：ZK-A1 项目不得因子串包含而认领 ZK-A10 的分析。"""
        analysis = _create_zk_a10_analysis()
        chain = client.get(
            f"/api/cross-module/chain?project_id={PROJ_A}"
        ).json()["chains"][0]
        # 项目当前只有 ZK-A1、ZK-A2，ZK-A10 尚未登记 → 该分析不应出现在链路中。
        matched = [ba["id"] for ba in chain["bearing_analyses"]]
        assert analysis["id"] not in matched
        assert all("ZK-A10" not in ba["分析对象"] for ba in chain["bearing_analyses"])


class TestEvidenceReviewWorkflow:
    def test_full_workflow_processing_then_approved_with_original_receipt(self):
        # 1) 登记 ZK-A10 分析，但项目下先只有 ZK-A1 等已登记孔。
        analysis = _create_zk_a10_analysis()
        report = _create_report()

        # 2) 发起取证并提交校核：主孔未登记、分析未签认 → 处理中。
        resp = client.post(
            f"/api/survey_report/{report['id']}/actions",
            json={"action": "提交校核", "params": {"分析记录id": analysis["id"]}},
        )
        body = resp.json()
        assert body["ok"] is True
        receipt_no = body["entry"]["关联取证单号"]
        assert receipt_no
        receipt = client.get(f"/api/evidence/{receipt_no}").json()
        assert receipt["状态"] == "处理中"
        assert receipt["主孔孔号"] == "ZK-A10"
        assert receipt["主孔登记核实"] == "未登记"
        assert any("ZK-A10" in item for item in receipt["待处理项"])
        assert any("签认" in item for item in receipt["待处理项"])
        assert body["entry"]["status"] == "待校核"

        # 3) 校核处理期间补齐：主孔正式登记到本项目 + 分析员签认。
        _register_zk_a10(PROJ_A)
        for action in ("开始分析", "提交结果", "复核通过"):
            sign = client.post(
                f"/api/bearing_capacity/{analysis['id']}/actions",
                json={"action": action},
            )
            assert sign.json()["ok"] is True
        signed = client.get(f"/api/bearing_capacity/{analysis['id']}").json()
        assert signed["分析签认"] is True
        assert signed["签认主孔"] == "ZK-A10"

        # 4) 校核员回到原申请，凭原取证单号继续办理 → 可沿用，无需重新交件。
        reply = client.post("/api/evidence/review-reply", json={
            "报告记录id": report["id"],
            "取证单号": receipt_no,
        }).json()
        assert reply["ok"] is True
        assert "沿用原校核请求" in reply["message"]
        updated = client.get(f"/api/evidence/{receipt_no}").json()
        assert updated["状态"] == "可办理"
        assert updated["主孔归属本项目"] is True
        assert updated["分析签认"] is True
        assert updated["退回原因"] == ""
        # 同一取证单号贯穿始终，没有生成新单号。
        assert reply["entry"]["关联取证单号"] == receipt_no

        # 5) 材料补齐后该分析正式计入本项目链路，且只出现一次。
        chain = client.get(
            f"/api/cross-module/chain?project_id={PROJ_A}"
        ).json()["chains"][0]
        matched = [ba for ba in chain["bearing_analyses"] if ba["id"] == analysis["id"]]
        assert len(matched) == 1
        receipts = chain["evidence_receipts"]
        assert any(r["取证单号"] == receipt_no for r in receipts)

    def test_reject_when_primary_borehole_belongs_to_other_project(self):
        analysis = _create_zk_a10_analysis()
        report = _create_report()
        submit = client.post(
            f"/api/survey_report/{report['id']}/actions",
            json={"action": "提交校核", "params": {"分析记录id": analysis["id"]}},
        ).json()
        receipt_no = submit["entry"]["关联取证单号"]

        # ZK-A10 登记到了别的项目。
        _register_zk_a10("PROJ-0002")
        reply = client.post("/api/evidence/review-reply", json={
            "报告记录id": report["id"],
            "取证单号": receipt_no,
        }).json()
        assert reply["ok"] is True
        receipt = client.get(f"/api/evidence/{receipt_no}").json()
        assert receipt["状态"] == "退回重办"
        assert receipt["主孔归属本项目"] is False
        assert "不属于本项目" in receipt["退回原因"]
        assert receipt["待处理项"]
        # 报告被退回编写环节，外工程孔承载力不得进入本工程报告。
        assert reply["entry"]["status"] == "编写中"

        # 编写人凭原取证单号即可查询退回原因和待处理项。
        queried = client.get(f"/api/evidence/{receipt_no}").json()
        assert queried["退回原因"] == receipt["退回原因"]

    def test_unconfirmed_primary_keeps_text_and_allows_manual_review(self):
        resp = client.post("/api/bearing_capacity", json={
            "values": {
                "分析对象": "场地ZK-A1与ZK-A10对比分析，暂未明确主孔",
                "持力层深度(m)": "20.0",
                "承载力特征值(kPa)": "2000",
            }
        })
        analysis = resp.json()["entry"]
        report = _create_report()
        submit = client.post(
            f"/api/survey_report/{report['id']}/actions",
            json={"action": "提交校核", "params": {"分析记录id": analysis["id"]}},
        ).json()
        receipt_no = submit["entry"]["关联取证单号"]
        receipt = client.get(f"/api/evidence/{receipt_no}").json()
        assert receipt["状态"] == "退回重办"
        assert receipt["主孔是否确认"] is False
        assert "人工核查" in receipt["退回原因"]
        # 原始依据仍可在分析记录中完整查看。
        detail = client.get(f"/api/bearing_capacity/{analysis['id']}").json()
        assert "暂未明确主孔" in detail["分析对象"]

    def test_submit_without_analysis_id_is_rejected(self):
        report = _create_report()
        resp = client.post(
            f"/api/survey_report/{report['id']}/actions",
            json={"action": "提交校核"},
        )
        body = resp.json()
        assert body["ok"] is False
        assert "分析记录id" in body["message"]

    def test_receipt_from_other_report_cannot_be_used(self):
        analysis = _create_zk_a10_analysis()
        report_a = _create_report()
        submit = client.post(
            f"/api/survey_report/{report_a['id']}/actions",
            json={"action": "提交校核", "params": {"分析记录id": analysis["id"]}},
        ).json()
        receipt_no = submit["entry"]["关联取证单号"]

        report_b = _create_report()
        resp = client.post("/api/evidence/review-reply", json={
            "报告记录id": report_b["id"],
            "取证单号": receipt_no,
        })
        assert resp.json()["ok"] is False
        assert "不属于本报告" in resp.json()["message"]

    def test_evidence_list_endpoint(self):
        analysis = _create_zk_a10_analysis()
        report = _create_report()
        client.post(
            f"/api/survey_report/{report['id']}/actions",
            json={"action": "提交校核", "params": {"分析记录id": analysis["id"]}},
        )
        body = client.get("/api/evidence").json()
        assert body["total"] >= 1
        assert "取证单号" in body["items"][0]
