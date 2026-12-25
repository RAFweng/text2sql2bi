"""API 路由聚合：统一注册各子路由到 /api/v1。"""
from fastapi import APIRouter

from app.api.routes import health, schema_catalog_router, queries, history, dashboards, suggestions, eval, semantic, metric

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(schema_catalog_router.router)
api_router.include_router(queries.router)
api_router.include_router(history.router)
api_router.include_router(dashboards.router)
api_router.include_router(suggestions.router)
api_router.include_router(eval.router)
api_router.include_router(semantic.router)
api_router.include_router(metric.router)
