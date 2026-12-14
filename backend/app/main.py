from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.deps import AppContainer
from app.routers import artwork, covers, exports, library, planner, settings


def create_app(container: AppContainer | None = None) -> FastAPI:
    app = FastAPI(title="CD Writer LX", version="0.1.0")
    app.state.container = container

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(library.router)
    app.include_router(artwork.router)
    app.include_router(planner.router)
    app.include_router(covers.router)
    app.include_router(exports.router)
    app.include_router(settings.router)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "app": "CD Writer LX"}

    # Mount static SPA bundle if built
    static_candidates = [
        Path(__file__).resolve().parent.parent / "static",
        Path(__file__).resolve().parents[2] / "frontend" / "dist",
    ]
    static_dir = next((p for p in static_candidates if p.is_dir() and (p / "index.html").is_file()), None)

    if static_dir is not None:
        assets_dir = static_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str) -> FileResponse:
            candidate = (static_dir / full_path).resolve()
            if full_path and candidate.is_file():
                try:
                    candidate.relative_to(static_dir.resolve())
                    return FileResponse(candidate)
                except ValueError:
                    pass
            return FileResponse(static_dir / "index.html")

    return app


app = create_app()
