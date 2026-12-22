from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware

from app.core.clients import close_clients
from app.core.config import get_settings
from app.core.database import close_pools, create_meta_pool, create_query_pool
from app.api.router import api_router


# 这里创建一个 create_app文件，得到app 对象
@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        await create_meta_pool()
        await create_query_pool()
    except Exception as e:
        print(f"连接池预热失败，将在首次请求时重试：{e}")
    yield  # 是一个分水岭，这个词之前 是app创建前的代码，这个之后是app 销毁之后做的事情
    await close_clients()
    await close_pools()


def create_app() -> FastAPI:
    application = FastAPI(
        title="自然语言转SQL",
        version="0.1.0",
        lifespan=lifespan
    )

    settings = get_settings()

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
