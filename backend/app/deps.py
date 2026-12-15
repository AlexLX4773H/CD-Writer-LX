from __future__ import annotations

from pathlib import Path

from fastapi import Request

from app.config import (
    get_anime_container_root,
    get_config_container_root,
    get_export_container_root,
)
from app.db.store import AppStore
from app.models.library import AnimeRootMapping, LibraryIndex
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
        self._explicit_anime_root = anime_root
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
            anime_roots_provider=self.get_allowed_anime_roots,
        )
        self.recent_plans: dict[str, BurnPlan] = {}

    def get_effective_roots(self) -> list[AnimeRootMapping]:
        settings = self.store.get_settings()
        if settings.anime_roots:
            roots = [r.model_copy() for r in settings.anime_roots]
            if self._explicit_anime_root is not None and not self.store.has_custom_anime_roots():
                roots[0].container_path = str(self._explicit_anime_root)
                roots[0].windows_host_root = settings.windows_host_root
            return roots
        return [
            AnimeRootMapping(
                id="root_1",
                label="Primary",
                container_path=str(self.anime_root),
                windows_host_root=settings.windows_host_root,
                enabled=True,
            )
        ]

    def get_allowed_anime_roots(self) -> list[Path]:
        roots = [Path(r.container_path) for r in self.get_effective_roots() if r.container_path.strip()]
        if self.anime_root not in roots:
            roots.insert(0, self.anime_root)
        return roots

    def get_library(self, force_scan: bool = False) -> LibraryIndex:
        if not force_scan:
            cached = self.store.get_library_cache()
            if cached is not None:
                return cached
        ext_ids = self.store.get_all_external_ids()
        effective_roots = self.get_effective_roots()
        scanned = scan_library(
            container_root=Path(effective_roots[0].container_path) if effective_roots else self.anime_root,
            config_root=self.config_root,
            external_ids_by_franchise=ext_ids,
            roots=effective_roots,
        )
        self.store.save_library_cache(scanned)
        return scanned


def get_container(request: Request) -> AppContainer:
    if getattr(request.app.state, "container", None) is None:
        request.app.state.container = AppContainer()
    return request.app.state.container
