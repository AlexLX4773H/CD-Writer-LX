from __future__ import annotations

from pathlib import Path

from fastapi import Request

from app.config import (
    get_anime_container_root,
    get_config_container_root,
    get_export_container_root,
)
from app.db.store import AppStore
from app.models.library import LibraryIndex
from app.models.planner import BurnPlan
from app.services.artwork_fetcher import ArtworkFetcher
from app.services.scanner import scan_library


class AppContainer:
    """Application runtime container holding store, fetcher, path roots, and recent plans."""

    def __init__(
        self,
        anime_root: Path | None = None,
        config_root: Path | None = None,
        export_root: Path | None = None,
    ) -> None:
        self.anime_root = anime_root or get_anime_container_root()
        self.config_root = config_root or get_config_container_root()
        self.export_root = export_root or get_export_container_root()
        self.config_root.mkdir(parents=True, exist_ok=True)
        self.export_root.mkdir(parents=True, exist_ok=True)
        self.store = AppStore(self.config_root / "app.db")
        self.fetcher = ArtworkFetcher(
            store=self.store,
            config_root=self.config_root,
            anime_root=self.anime_root,
        )
        self.recent_plans: dict[str, BurnPlan] = {}

    def get_library(self, force_scan: bool = False) -> LibraryIndex:
        if not force_scan:
            cached = self.store.get_library_cache()
            if cached is not None:
                return cached
        ext_ids = self.store.get_all_external_ids()
        scanned = scan_library(
            container_root=self.anime_root,
            config_root=self.config_root,
            external_ids_by_franchise=ext_ids,
        )
        self.store.save_library_cache(scanned)
        return scanned


def get_container(request: Request) -> AppContainer:
    if getattr(request.app.state, "container", None) is None:
        request.app.state.container = AppContainer()
    return request.app.state.container
