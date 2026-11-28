"""业务路由汇总：固定路径的取证路由在前，通用资源动态路由在后。"""
from __future__ import annotations

from app.routers import evidence, resource

ROUTERS = [evidence, resource]
