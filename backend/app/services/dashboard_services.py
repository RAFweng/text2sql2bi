"""看板服务：按数据源隔离的列表/保存/删除。"""
from app.datasources import get_datasource
from app.repositories.dashboards import (
    create_dashboard,
    delete_dashboard,
    list_dashboards,
)
from app.schemas.schema import Dashboard, DashboardCreate


async def get_dashboards() -> list[Dashboard]:
    datasource_id = get_datasource().id
    return [
        Dashboard(**item)
        for item in await list_dashboards(datasource_id)
    ]


async def save_dashboard(body: DashboardCreate) -> Dashboard:
    datasource_id = get_datasource().id
    result = await create_dashboard(datasource_id, body)
    return Dashboard(**result)


async def remove_dashboard(dashboard_id: str) -> bool:
    datasource_id = get_datasource().id
    return await delete_dashboard(datasource_id, dashboard_id)
