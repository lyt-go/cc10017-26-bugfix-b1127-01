"""孔号识别工具。

旧实现用 ``"ZK-A1" in 分析对象`` 做归属判断，``ZK-A1`` 会被
``ZK-A10`` 的文字包含，导致同一段提到两口孔的分析被按相近前缀
重复计入两个项目孔。这里改为：

1. 用词法规则提取文本中出现的**完整孔号**（``ZK-`` 前缀 + 字母段 + 数字段），
   不再做子串包含判断，``ZK-A1`` 与 ``ZK-A10`` 因此天然不会互相命中；
2. 结合“对照/对比/参照/参考”等措辞识别辅助对照孔；
3. 在提取结果中判定正式主孔，无法判定时保留全部孔号交人工核查。
"""
from __future__ import annotations

import re
from typing import Any

# 完整孔号：ZK- 前缀（大小写不敏感），字母段 + 数字段均不可为空。
# 两侧用边界约束，保证 ZK-A1 不会从 ZK-A10 中被截出来。
BOREHOLE_PATTERN = re.compile(r"(?<![0-9A-Za-z])ZK-([A-Za-z]+)(\d+)(?![0-9A-Za-z])", re.IGNORECASE)

# 对照孔提示词：命中这些词的小句里出现的孔号视为辅助对照孔。
REFERENCE_MARKERS = ("对照孔", "对照", "对比孔", "对比", "参照孔", "参照", "参考孔", "参考")
# 主孔提示词：用于在多个非对照孔之间进一步判断正式主孔。
PRIMARY_MARKERS = ("主孔", "正式", "采用", "主桩")


def extract_borehole_codes(text: Any) -> list[str]:
    """按出现顺序提取文本中的完整孔号，去重后返回（保留原大小写）。"""
    if text is None:
        return []
    raw = str(text)
    seen: set[str] = set()
    codes: list[str] = []
    for match in BOREHOLE_PATTERN.finditer(raw):
        code = match.group(0).upper()
        if code not in seen:
            seen.add(code)
            codes.append(code)
    return codes


def _clauses(text: str) -> list[str]:
    """按中英文标点把整段描述切成小句，用于判断某个孔号是否处于对照措辞中。"""
    return [part for part in re.split(r"[，。；、,;.\n（）()\[\]【】]", text) if part.strip()]


def identify_boreholes(text: Any) -> dict[str, Any]:
    """识别一段文字中的孔号并区分正式主孔与辅助对照孔。

    返回结构：
      ``codes``            全部识别到的完整孔号（去重、保序）
      ``primary_code``     正式主孔孔号；无法确认时为 None，交人工核查
      ``reference_codes``  辅助对照孔孔号
      ``unconfirmed``      主孔是否未确认（True 时报告章节仍可展示，但不能直接采用）
      ``raw_text``         原始文字，完整留存以便人工核查原始依据
    """
    raw = "" if text is None else str(text)
    codes = extract_borehole_codes(raw)
    reference_codes: list[str] = []
    primary_hint_codes: list[str] = []

    for clause in _clauses(raw):
        clause_codes = extract_borehole_codes(clause)
        if not clause_codes:
            continue
        is_reference = any(marker in clause for marker in REFERENCE_MARKERS)
        is_primary = any(marker in clause for marker in PRIMARY_MARKERS)
        for code in clause_codes:
            if is_reference and code not in reference_codes:
                reference_codes.append(code)
            if is_primary and code not in primary_hint_codes:
                primary_hint_codes.append(code)

    non_reference = [code for code in codes if code not in reference_codes]

    primary_code: str | None = None
    if len(non_reference) == 1:
        # 只有一个非对照孔，即正式主孔。
        primary_code = non_reference[0]
    elif len(non_reference) > 1:
        # 多个非对照孔时，优先采信带主孔措辞的孔号。
        for code in primary_hint_codes:
            if code in non_reference:
                primary_code = code
                break

    return {
        "codes": codes,
        "primary_code": primary_code,
        "reference_codes": reference_codes,
        "unconfirmed": primary_code is None,
        "raw_text": raw,
    }
