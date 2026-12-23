"""FastAPI 应用入口：装配中间件、路由与生命周期。"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.cors import CORSMiddleware

from app.core.clients import close_clients
from app.core.config import get_settings
from app.repositories.database import close_pools, create_meta_pool
from app.datasources import get_datasource
from app.api.router import api_router

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        await create_meta_pool()
        get_datasource()  # 预热当前 active 数据源（校验配置）
    except Exception as e:
        logger.warning("初始化失败，将在首次请求时重试：%s", e)
    yield  # 是一个分水岭，这个词之前 是app创建前的代码，这个之后是app 销毁之后做的事情
    await close_clients()
    await close_pools()
    await get_datasource().close()


def create_app() -> FastAPI:
    application = FastAPI(
        title="自然语言转SQL",
        version="0.1.0",
        lifespan=lifespan
    )

    # ↓ 新增：未捕获异常统一兜底
    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        return JSONResponse(
            status_code=500,
            content={"detail": f"服务器内部错误：{exc.__class__.__name__}"},
        )

    # 实现跨域的代码
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # 加载路由，指定前缀
    application.include_router(
        api_router,
        prefix=settings.API_PREFIX,
    )

    @application.get("/")
    async def root() -> dict:
        return {
            "name": "Text2SQL2BI",
            "docs": "/docs",
            "health": f"{settings.API_PREFIX}/health",
        }

    return application


app = create_app()
