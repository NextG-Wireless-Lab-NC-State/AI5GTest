"""NextGLab Testing Toolkit FastAPI entrypoint."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ngl.config import get_settings
from ngl.routers import (
    artifacts,
    chat,
    debug,
    env,
    gen,
    logs,
    runs,
    settings as settings_router,
    sut,
    stack,
    testcases,
    val,
    workspace,
)

settings = get_settings()
settings.ensure_dirs()

app = FastAPI(title=settings.product, version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(gen.router, prefix="/api")
app.include_router(val.router, prefix="/api")
app.include_router(debug.router, prefix="/api")
app.include_router(artifacts.router, prefix="/api")
app.include_router(env.router, prefix="/api")
app.include_router(runs.router, prefix="/api")
app.include_router(chat.router, prefix="/api")
app.include_router(testcases.router, prefix="/api")
app.include_router(settings_router.router, prefix="/api")
app.include_router(stack.router, prefix="/api")
app.include_router(sut.router, prefix="/api")
app.include_router(workspace.router, prefix="/api")
app.include_router(logs.router, prefix="/api")


@app.get("/health")
def health():
    return {"ok": True, "service": "nextglab-testing-toolkit", "product": settings.product}


def main():
    import uvicorn

    uvicorn.run(
        "ngl.main:app",
        host=settings.backend_host,
        port=settings.backend_port,
        reload=False,
    )


if __name__ == "__main__":
    main()
