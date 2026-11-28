"""领域错误：服务层抛出的可预期业务错误，由路由层转成统一失败回执。"""
from __future__ import annotations


class DomainError(Exception):
    """业务规则不满足时抛出，message 直接作为接口 message 返回给调用方。"""
