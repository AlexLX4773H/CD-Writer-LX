from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app.config import MEDIA_SPECS, MediaType, get_env_api_keys, get_windows_host_root
from app.models.cover import CoverConfig
from app.models.library import ExternalIds, LibraryIndex


class AppSettings(BaseModel):
    windows_host_root: str = Field(default_factory=get_windows_host_root)
    media_capacities: dict[MediaType, int] = Field(
        default_factory=lambda: {
            "CD": MEDIA_SPECS["CD"].default_usable_bytes,
            "DVD": MEDIA_SPECS["DVD"].default_usable_bytes,
            "BD": MEDIA_SPECS["BD"].default_usable_bytes,
        }
    )
    safety_margin_percent: float = 0.0
    flatten_release_subfolders: bool = True
    avoid_orphan_single_episode: bool = True
    default_font: str = "Pristina"
    save_fetched_art_to_cd_folder: bool = False
    fanart_tv_api_key: str = ""
    fanart_tv_client_key: str = ""
    tmdb_api_key: str = ""

    def effective_capacity_bytes(self, media_type: MediaType) -> int:
        base = self.media_capacities.get(media_type, MEDIA_SPECS[media_type].default_usable_bytes)
        margin = max(0.0, min(25.0, float(self.safety_margin_percent)))
        return max(1, int(base * (1.0 - margin / 100.0)))


class SettingsPublicResponse(BaseModel):
    windows_host_root: str
    media_capacities: dict[MediaType, int]
    effective_capacities: dict[MediaType, int]
    safety_margin_percent: float
    flatten_release_subfolders: bool
    avoid_orphan_single_episode: bool
    default_font: str
    save_fetched_art_to_cd_folder: bool
    has_fanart_tv_api_key: bool
    has_fanart_tv_client_key: bool
    has_tmdb_api_key: bool
    fanart_tv_api_key_masked: str
    fanart_tv_client_key_masked: str
    tmdb_api_key_masked: str


class SettingsUpdateRequest(BaseModel):
    windows_host_root: str | None = None
    media_capacities: dict[MediaType, int] | None = None
    safety_margin_percent: float | None = None
    flatten_release_subfolders: bool | None = None
    avoid_orphan_single_episode: bool | None = None
    default_font: str | None = None
    save_fetched_art_to_cd_folder: bool | None = None
    fanart_tv_api_key: str | None = None
    fanart_tv_client_key: str | None = None
    tmdb_api_key: str | None = None


def _mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 4:
        return "••••"
    return f"••••{value[-4:]}"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class AppStore:
    """Thread-safe SQLite storage for settings, library cache, ID mappings, and cover overrides."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS library_cache (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    payload_json TEXT NOT NULL,
                    scanned_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS external_ids (
                    franchise_id TEXT PRIMARY KEY,
                    anilist_id INTEGER,
                    mal_id INTEGER,
                    tvdb_id INTEGER,
                    tmdb_id INTEGER,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS cover_configs (
                    plan_disc_key TEXT PRIMARY KEY,
                    config_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )

    def get_settings(self) -> AppSettings:
        env_keys = get_env_api_keys()
        default = AppSettings(
            fanart_tv_api_key=env_keys["fanart_tv_api_key"],
            fanart_tv_client_key=env_keys["fanart_tv_client_key"],
            tmdb_api_key=env_keys["tmdb_api_key"],
        )
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value_json FROM settings WHERE key = 'app_settings'").fetchone()
            if not row:
                return default
            stored = json.loads(row["value_json"])
            merged = default.model_dump()
            for k, v in stored.items():
                if k in {"fanart_tv_api_key", "fanart_tv_client_key", "tmdb_api_key"}:
                    # Prefer explicit non-empty DB value; fallback to env
                    if v:
                        merged[k] = v
                else:
                    merged[k] = v
            return AppSettings.model_validate(merged)

    def get_public_settings(self) -> SettingsPublicResponse:
        s = self.get_settings()
        return SettingsPublicResponse(
            windows_host_root=s.windows_host_root,
            media_capacities=s.media_capacities,
            effective_capacities={
                "CD": s.effective_capacity_bytes("CD"),
                "DVD": s.effective_capacity_bytes("DVD"),
                "BD": s.effective_capacity_bytes("BD"),
            },
            safety_margin_percent=s.safety_margin_percent,
            flatten_release_subfolders=s.flatten_release_subfolders,
            avoid_orphan_single_episode=s.avoid_orphan_single_episode,
            default_font=s.default_font,
            save_fetched_art_to_cd_folder=s.save_fetched_art_to_cd_folder,
            has_fanart_tv_api_key=bool(s.fanart_tv_api_key),
            has_fanart_tv_client_key=bool(s.fanart_tv_client_key),
            has_tmdb_api_key=bool(s.tmdb_api_key),
            fanart_tv_api_key_masked=_mask_secret(s.fanart_tv_api_key),
            fanart_tv_client_key_masked=_mask_secret(s.fanart_tv_client_key),
            tmdb_api_key_masked=_mask_secret(s.tmdb_api_key),
        )

    def update_settings(self, update: SettingsUpdateRequest) -> AppSettings:
        current = self.get_settings()
        data = current.model_dump()
        patch = update.model_dump(exclude_unset=True)
        for key, value in patch.items():
            if value is None:
                continue
            if key == "media_capacities":
                merged_caps = dict(data["media_capacities"])
                for media_code, cap in value.items():
                    if media_code in ("CD", "DVD", "BD") and int(cap) > 0:
                        merged_caps[media_code] = int(cap)
                data["media_capacities"] = merged_caps
            elif key in {"fanart_tv_api_key", "fanart_tv_client_key", "tmdb_api_key"}:
                data[key] = str(value).strip()
            else:
                data[key] = value
        updated = AppSettings.model_validate(data)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO settings (key, value_json, updated_at)
                VALUES ('app_settings', ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                (updated.model_dump_json(), _utc_now_iso()),
            )
        return updated

    def get_library_cache(self) -> LibraryIndex | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT payload_json FROM library_cache WHERE id = 1").fetchone()
            if not row:
                return None
            return LibraryIndex.model_validate_json(row["payload_json"])

    def save_library_cache(self, library: LibraryIndex) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO library_cache (id, payload_json, scanned_at)
                VALUES (1, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    scanned_at = excluded.scanned_at
                """,
                (library.model_dump_json(), library.scanned_at),
            )

    def get_external_ids(self, franchise_id: str) -> ExternalIds | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT anilist_id, mal_id, tvdb_id, tmdb_id FROM external_ids WHERE franchise_id = ?",
                (franchise_id,),
            ).fetchone()
            if not row:
                return None
            return ExternalIds(
                anilist_id=row["anilist_id"],
                mal_id=row["mal_id"],
                tvdb_id=row["tvdb_id"],
                tmdb_id=row["tmdb_id"],
            )

    def get_all_external_ids(self) -> dict[str, ExternalIds]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT franchise_id, anilist_id, mal_id, tvdb_id, tmdb_id FROM external_ids"
            ).fetchall()
            return {
                row["franchise_id"]: ExternalIds(
                    anilist_id=row["anilist_id"],
                    mal_id=row["mal_id"],
                    tvdb_id=row["tvdb_id"],
                    tmdb_id=row["tmdb_id"],
                )
                for row in rows
            }

    def save_external_ids(self, franchise_id: str, ids: ExternalIds) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO external_ids (franchise_id, anilist_id, mal_id, tvdb_id, tmdb_id, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(franchise_id) DO UPDATE SET
                    anilist_id = COALESCE(excluded.anilist_id, external_ids.anilist_id),
                    mal_id = COALESCE(excluded.mal_id, external_ids.mal_id),
                    tvdb_id = COALESCE(excluded.tvdb_id, external_ids.tvdb_id),
                    tmdb_id = COALESCE(excluded.tmdb_id, external_ids.tmdb_id),
                    updated_at = excluded.updated_at
                """,
                (
                    franchise_id,
                    ids.anilist_id,
                    ids.mal_id,
                    ids.tvdb_id,
                    ids.tmdb_id,
                    _utc_now_iso(),
                ),
            )

    def save_cover_config(self, plan_disc_key: str, cover: CoverConfig) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO cover_configs (plan_disc_key, config_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(plan_disc_key) DO UPDATE SET
                    config_json = excluded.config_json,
                    updated_at = excluded.updated_at
                """,
                (plan_disc_key, cover.model_dump_json(), _utc_now_iso()),
            )

    def get_cover_config(self, plan_disc_key: str) -> CoverConfig | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT config_json FROM cover_configs WHERE plan_disc_key = ?",
                (plan_disc_key,),
            ).fetchone()
            if not row:
                return None
            return CoverConfig.model_validate_json(row["config_json"])

    def delete_cover_config(self, plan_disc_key: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM cover_configs WHERE plan_disc_key = ?", (plan_disc_key,))

    def get_meta(self, key: str) -> Any | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value_json FROM settings WHERE key = ?", (key,)).fetchone()
            if not row:
                return None
            return json.loads(row["value_json"])

    def set_meta(self, key: str, value: Any) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO settings (key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                (key, json.dumps(value), _utc_now_iso()),
            )
