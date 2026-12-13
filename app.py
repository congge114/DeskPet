from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import mimetypes
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from api.routes import AppServices, router as api_router
from api.ws import router as ws_router
from core.config import ConfigIOError
from core.paths import get_data_dir, get_static_dir
from core.version import APP_NAME, APP_VERSION

# Windows registries may omit .webp or corrupt .js/.css MIME mappings for StaticFiles.
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")


def create_app(data_dir: Path | None = None) -> FastAPI:
    services = AppServices(get_data_dir(data_dir))

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await services.initialize()
        try:
            yield
        finally:
            await services.close()

    app = FastAPI(title=APP_NAME, version=APP_VERSION, lifespan=lifespan)
    app.state.services = services

    @app.exception_handler(ConfigIOError)
    async def config_io_error_handler(_: Request, exc: ConfigIOError) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"detail": str(exc), "config_path": str(exc.path)},
            headers={"Cache-Control": "no-store"},
        )
    app.include_router(api_router)
    app.include_router(ws_router)

    static_dir = get_static_dir()
    if static_dir.is_dir():
        app.mount("/static", StaticFiles(directory=static_dir), name="static")

    @app.get("/custom-pets/{pack_id}/{filename}", include_in_schema=False)
    async def custom_pet_sprite(pack_id: str, filename: str) -> Response:
        resolved = services.character_packs.resolve_sprite_file(pack_id, filename)
        if resolved is None:
            raise HTTPException(404, "Sprite not found")
        return FileResponse(resolved, headers={"Cache-Control": "no-cache"})

    @app.api_route("/favicon.ico", methods=["GET", "HEAD"], include_in_schema=False)
    async def favicon() -> Response:
        icon = static_dir / "favicon.png"
        if icon.is_file():
            return FileResponse(icon, media_type="image/png")
        return Response(status_code=204)

    @app.get("/", include_in_schema=False)
    async def settings_page() -> Response:
        index = static_dir / "index.html"
        if index.is_file():
            return FileResponse(index)
        return HTMLResponse(
            '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>DeskPet</title>'
            '<main><h1>DeskPet</h1><p>桌面宠物设置服务已就绪。</p><a href="/companion">打开桌宠预览</a></main></html>'
        )

    @app.get("/companion", include_in_schema=False)
    async def companion_page() -> Response:
        page = static_dir / "companion.html"
        if page.is_file():
            return FileResponse(page)
        return HTMLResponse(
            '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>DeskPet Companion</title>'
            '<main><h1>DeskPet 桌面伴侣</h1><p>桌面伴侣页面暂不可用。</p><a href="/">设置中心</a></main></html>'
        )

    return app
