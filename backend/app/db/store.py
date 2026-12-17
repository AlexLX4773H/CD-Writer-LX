from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app.config import (
    MEDIA_SPECS,
    MediaType,
    get_env_anime_roots,
    get_env_api_keys,
    get_user_env_api_keys,
    get_windows_host_root,
)
from app.models.cover import CoverConfig, PrintMediaPreset
from app.models.library import AnimeRootMapping, ExternalIds, LibraryIndex


def _default_anime_roots() -> list[AnimeRootMapping]:
    return [AnimeRootMapping.model_validate(item) for item in get_env_anime_roots()]


def _default_print_presets() -> list[PrintMediaPreset]:
    return [
        PrintMediaPreset(id="hp_dvd", name="Hp DVD", inner_mm=23.0, outer_mm=118.0, media_type="DVD"),
        PrintMediaPreset(id="sticker_label", name="Sticker Label", inner_mm=20.0, outer_mm=118.0, media_type="ANY"),
        PrintMediaPreset(id="verb_bd", name="Verb BD", inner_mm=22.0, outer_mm=118.0, media_type="BD"),
        PrintMediaPreset(id="verb_cd", name="Verb CD", inner_mm=23.0, outer_mm=118.0, media_type="CD"),
    ]


class AppSettings(BaseModel):
    windows_host_root: str = Field(default_factory=get_windows_host_root)
    anime_roots: list[AnimeRootMapping] = Field(default_factory=_default_anime_roots)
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
    save_exports_to_cd_folder: bool = True
    per_season_artwork: bool = False
    save_multiple_art_variants: bool = False
    print_presets: list[PrintMediaPreset] = Field(default_factory=_default_print_presets)
    default_print_preset_id: str | None = None
    fanart_tv_api_key: str = ""
    fanart_tv_client_key: str = ""
    tmdb_api_key: str = ""

    def effective_capacity_bytes(self, media_type: MediaType) -> int:
        base = self.media_capacities.get(media_type, MEDIA_SPECS[media_type].default_usable_bytes)
        margin = max(0.0, min(25.0, float(self.safety_margin_percent)))
        return max(1, int(base * (1.0 - margin / 100.0)))


class SettingsPublicResponse(BaseModel):
    windows_host_root: str
    anime_roots: list[AnimeRootMapping]
    media_capacities: dict[MediaType, int]
    effective_capacities: dict[MediaType, int]
    safety_margin_percent: float
    flatten_release_subfolders: bool
    avoid_orphan_single_episode: bool
    default_font: str
    save_fetched_art_to_cd_folder: bool
    save_exports_to_cd_folder: bool
    per_season_artwork: bool
    save_multiple_art_variants: bool
    print_presets: list[PrintMediaPreset]
    default_print_preset_id: str | None = None
    has_fanart_tv_api_key: bool
    has_fanart_tv_client_key: bool
    has_tmdb_api_key: bool
    fanart_tv_api_key_masked: str
    fanart_tv_client_key_masked: str
    tmdb_api_key_masked: str


class SettingsUpdateRequest(BaseModel):
    windows_host_root: str | None = None
    anime_roots: list[AnimeRootMapping] | None = None
    media_capacities: dict[MediaType, int] | None = None
    safety_margin_percent: float | None = None
    flatten_release_subfolders: bool | None = None
    avoid_orphan_single_episode: bool | None = None
    default_font: str | None = None
    save_fetched_art_to_cd_folder: bool | None = None
    save_exports_to_cd_folder: bool | None = None
    per_season_artwork: bool | None = None
    save_multiple_art_variants: bool | None = None
    print_presets: list[PrintMediaPreset] | None = None
    default_print_preset_id: str | None = None
    fanart_tv_api_key: str | None = None
    fanart_tv_client_key: str | None = None
    tmdb_api_key: str | None = None


_API_KEY_FIELDS = ("fanart_tv_api_key", "fanart_tv_client_key", "tmdb_api_key")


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

    def _load_stored_settings_dict(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value_json FROM settings WHERE key = 'app_settings'").fetchone()
            if not row:
                return {}
            try:
                parsed = json.loads(row["value_json"])
                return parsed if isinstance(parsed, dict) else {}
            except Exception:
                return {}

    def has_custom_anime_roots(self) -> bool:
        return bool(self._load_stored_settings_dict().get("_custom_anime_roots"))

    def get_settings(self) -> AppSettings:
        env_keys = get_env_api_keys()
        default = AppSettings(
            fanart_tv_api_key=env_keys["fanart_tv_api_key"],
            fanart_tv_client_key=env_keys["fanart_tv_client_key"],
            tmdb_api_key=env_keys["tmdb_api_key"],
        )
        stored = self._load_stored_settings_dict()
        if not stored:
            return default
        merged = default.model_dump()
        for k, v in stored.items():
            if k in {"_custom_anime_roots", "_custom_save_exports"}:
                continue
            if k in _API_KEY_FIELDS:
                # Prefer explicit non-empty DB value; fallback to runtime env / build default
                if v:
                    merged[k] = v
            elif k in {"anime_roots", "print_presets"}:
                if isinstance(v, list) and len(v) > 0:
                    merged[k] = v
            else:
                merged[k] = v
        if not stored.get("_custom_save_exports"):
            merged["save_exports_to_cd_folder"] = default.save_exports_to_cd_folder
        return AppSettings.model_validate(merged)

    def get_public_settings(self) -> SettingsPublicResponse:
        s = self.get_settings()
        stored = self._load_stored_settings_dict()
        user_env = get_user_env_api_keys()
        # Never expose or indicate built-in/default API keys in Settings or public API responses;
        # only report keys the user explicitly entered in Settings or supplied at runtime.
        user_fanart = str(stored.get("fanart_tv_api_key") or "").strip() or user_env["fanart_tv_api_key"]
        user_fanart_client = (
            str(stored.get("fanart_tv_client_key") or "").strip() or user_env["fanart_tv_client_key"]
        )
        user_tmdb = str(stored.get("tmdb_api_key") or "").strip() or user_env["tmdb_api_key"]
        return SettingsPublicResponse(
            windows_host_root=s.windows_host_root,
            anime_roots=s.anime_roots,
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
            save_exports_to_cd_folder=s.save_exports_to_cd_folder,
            per_season_artwork=s.per_season_artwork,
            save_multiple_art_variants=s.save_multiple_art_variants,
            print_presets=s.print_presets,
            default_print_preset_id=s.default_print_preset_id,
            has_fanart_tv_api_key=bool(user_fanart),
            has_fanart_tv_client_key=bool(user_fanart_client),
            has_tmdb_api_key=bool(user_tmdb),
            fanart_tv_api_key_masked=_mask_secret(user_fanart),
            fanart_tv_client_key_masked=_mask_secret(user_fanart_client),
            tmdb_api_key_masked=_mask_secret(user_tmdb),
        )

    def update_settings(self, update: SettingsUpdateRequest) -> AppSettings:
        current = self.get_settings()
        stored = self._load_stored_settings_dict()
        was_custom_roots = bool(stored.get("_custom_anime_roots"))
        was_custom_save_exports = bool(stored.get("_custom_save_exports"))
        data = current.model_dump()
        # Never persist baked/default API keys into SQLite; only keep keys explicitly entered by user.
        for key in _API_KEY_FIELDS:
            data[key] = str(stored.get(key) or "").strip()
        patch = update.model_dump(exclude_unset=True)
        for key, value in patch.items():
            if value is None:
                if key == "default_print_preset_id":
                    data[key] = None
                continue
            if key == "media_capacities":
                merged_caps = dict(data["media_capacities"])
                for media_code, cap in value.items():
                    if media_code in ("CD", "DVD", "BD") and int(cap) > 0:
                        merged_caps[media_code] = int(cap)
                data["media_capacities"] = merged_caps
            elif key == "anime_roots":
                cleaned_roots: list[dict[str, Any]] = []
                for idx, item in enumerate(value, start=1):
                    cpath = str(item.get("container_path") or "").strip()
                    if not cpath:
                        continue
                    wpath = str(item.get("windows_host_root") or cpath).strip()
                    rid = str(item.get("id") or f"root_{idx}").strip()
                    rlabel = str(item.get("label") or (f"Primary" if idx == 1 else f"Folder {idx}")).strip()
                    cleaned_roots.append(
                        {
                            "id": rid,
                            "label": rlabel,
                            "container_path": cpath,
                            "windows_host_root": wpath,
                            "enabled": bool(item.get("enabled", True)),
                        }
                    )
                if cleaned_roots:
                    data["anime_roots"] = cleaned_roots
                    if "windows_host_root" not in patch:
                        data["windows_host_root"] = cleaned_roots[0]["windows_host_root"]
            elif key == "print_presets":
                cleaned_presets: list[dict[str, Any]] = []
                for idx, item in enumerate(value, start=1):
                    name = str(item.get("name") or "").strip()
                    if not name:
                        continue
                    inner_mm = max(5.0, min(60.0, float(item.get("inner_mm", 23.0))))
                    outer_mm = max(70.0, min(120.0, float(item.get("outer_mm", 118.0))))
                    if outer_mm <= inner_mm:
                        outer_mm = min(120.0, inner_mm + 20.0)
                    mtype = str(item.get("media_type") or "ANY").upper()
                    if mtype not in {"CD", "DVD", "BD", "ANY"}:
                        mtype = "ANY"
                    cleaned_presets.append(
                        {
                            "id": str(item.get("id") or f"preset_{idx}").strip(),
                            "name": name,
                            "inner_mm": round(inner_mm, 1),
                            "outer_mm": round(outer_mm, 1),
                            "media_type": mtype,
                        }
                    )
                if cleaned_presets:
                    data["print_presets"] = cleaned_presets
            elif key in {"fanart_tv_api_key", "fanart_tv_client_key", "tmdb_api_key"}:
                data[key] = str(value).strip()
            else:
                data[key] = value

        if "windows_host_root" in patch and "anime_roots" not in patch and data.get("anime_roots"):
            data["anime_roots"][0]["windows_host_root"] = data["windows_host_root"]

        updated = AppSettings.model_validate(data)
        payload_dict = updated.model_dump()
        payload_dict["_custom_anime_roots"] = was_custom_roots or ("anime_roots" in patch)
        payload_dict["_custom_save_exports"] = was_custom_save_exports or (
            "save_exports_to_cd_folder" in patch
        )
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO settings (key, value_json, updated_at)
                VALUES ('app_settings', ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                (json.dumps(payload_dict), _utc_now_iso()),
            )
        return self.get_settings()

    def get_library_cache(self) -> LibraryIndex | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT payload_json FROM library_cache WHERE id = 1").fetchone()
            payload = row["payload_json"] if row else None
        if payload is None:
            return None
        return LibraryIndex.model_validate_json(payload)

    def save_library_cache(self, library: LibraryIndex) -> None:
        payload = library.model_dump_json()
        scanned_at = library.scanned_at
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO library_cache (id, payload_json, scanned_at)
                VALUES (1, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    scanned_at = excluded.scanned_at
                """,
                (payload, scanned_at),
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

    def get_db_stats(self) -> dict[str, int]:
        with self._lock, self._connect() as conn:
            ext_row = conn.execute("SELECT COUNT(*) FROM external_ids").fetchone()
            cov_row = conn.execute("SELECT COUNT(*) FROM cover_configs").fetchone()
        return {
            "external_ids_mapped_count": int(ext_row[0]) if ext_row is not None else 0,
            "saved_cover_overrides_count": int(cov_row[0]) if cov_row is not None else 0,
        }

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
