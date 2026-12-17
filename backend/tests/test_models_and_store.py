import json
from pathlib import Path

from app.config import MEDIA_SPECS, get_env_api_keys, resolve_non_destructive_cd_target
from app.db.store import AppStore, SettingsUpdateRequest
from app.models.cover import CoverConfig
from app.models.library import AnimeFranchise, EpisodeItem, ExternalIds, LibraryIndex, SeasonEntry
from app.services.artwork_fetcher import _redact_secrets


def test_single_layer_media_specs_only():
    assert set(MEDIA_SPECS.keys()) == {"CD", "DVD", "BD"}
    assert MEDIA_SPECS["CD"].default_usable_bytes == 700_000_000
    assert MEDIA_SPECS["DVD"].default_usable_bytes == 4_620_000_000
    assert MEDIA_SPECS["BD"].default_usable_bytes == 24_200_000_000


def test_store_settings_and_library_roundtrip(tmp_path: Path):
    store = AppStore(tmp_path / "app.db")
    settings = store.get_settings()
    assert settings.windows_host_root == r"V:\Anime"
    assert settings.flatten_release_subfolders is True
    assert settings.save_fetched_art_to_cd_folder is False

    updated = store.update_settings(
        SettingsUpdateRequest(
            windows_host_root=r"D:\Media\Anime",
            safety_margin_percent=2.0,
            fanart_tv_api_key="secret-fanart-1234",
        )
    )
    assert updated.windows_host_root == r"D:\Media\Anime"
    assert updated.effective_capacity_bytes("DVD") == int(4_620_000_000 * 0.98)

    pub = store.get_public_settings()
    assert pub.has_fanart_tv_api_key is True
    assert pub.fanart_tv_api_key_masked == "••••1234"
    assert "secret-fanart" not in pub.model_dump_json()

    ep = EpisodeItem(
        id="ep1",
        filename="Dandadan - 01.mkv",
        relative_path="Anime_1/Dandadan/Dandadan - 01.mkv",
        container_path="/media/anime/Anime_1/Dandadan/Dandadan - 01.mkv",
        size_bytes=500_000_000,
        mtime="2026-01-01 12:00:00",
        episode_number=1.0,
        season_number=1,
    )
    season = SeasonEntry(
        id="s1",
        franchise_id="f1",
        bucket="Anime_1",
        folder_name="Dandadan",
        relative_dir="Anime_1/Dandadan",
        container_dir="/media/anime/Anime_1/Dandadan",
        primary_title="Dandadan",
        season_number=1,
        kind="season",
        episodes=[ep],
        total_size_bytes=500_000_000,
        episode_count=1,
    )
    franchise = AnimeFranchise(
        id="f1",
        primary_title="Dandadan",
        display_name="Dandadan",
        seasons=[season],
        total_size_bytes=500_000_000,
        total_episodes=1,
    )
    index = LibraryIndex(
        scanned_at="2026-01-01T00:00:00Z",
        container_root="/media/anime",
        franchises=[franchise],
        total_size_bytes=500_000_000,
        total_franchises=1,
        total_seasons=1,
        total_episodes=1,
    )
    store.save_library_cache(index)
    cached = store.get_library_cache()
    assert cached is not None
    assert cached.franchises[0].primary_title == "Dandadan"

    store.save_external_ids("f1", ExternalIds(anilist_id=171018, tvdb_id=439972))
    ids = store.get_external_ids("f1")
    assert ids is not None
    assert ids.anilist_id == 171018
    assert ids.tvdb_id == 439972

    cover = CoverConfig(disc_index=1, template_id="DL_001", featured_franchise_ids=["f1"])
    store.save_cover_config("plan1:1", cover)
    assert store.get_cover_config("plan1:1") == cover


def test_non_destructive_cd_target_never_overwrites_or_escapes(tmp_path: Path):
    anime_root = tmp_path / "anime"
    season_dir = anime_root / "Anime_1" / "Dandadan"
    season_dir.mkdir(parents=True)

    # First write creates cd/ and picks original name
    t1 = resolve_non_destructive_cd_target(anime_root, season_dir, "dandadan.jpg")
    assert t1 == (season_dir / "cd" / "dandadan.jpg").resolve()
    t1.write_bytes(b"existing-art")

    # Second write NEVER overwrites existing file — chooses unique suffix
    t2 = resolve_non_destructive_cd_target(anime_root, season_dir, "dandadan.jpg")
    assert t2 == (season_dir / "cd" / "dandadan_1.jpg").resolve()
    assert t1.read_bytes() == b"existing-art"

    # Escape attempt outside anime_root is rejected
    outside = tmp_path / "outside"
    outside.mkdir()
    assert resolve_non_destructive_cd_target(anime_root, outside, "x.jpg") is None


def test_build_api_keys_fallback_and_runtime_override(tmp_path: Path, monkeypatch):
    build_file = tmp_path / "build_api_keys.json"
    build_file.write_text(
        json.dumps(
            {
                "fanart_tv_api_key": "baked-fanart",
                "fanart_tv_client_key": "baked-client",
                "tmdb_api_key": "baked-tmdb",
            }
        ),
        encoding="utf-8",
    )

    # Empty compose env strings must still fall back to baked build defaults
    monkeypatch.setenv("FANART_TV_API_KEY", "")
    monkeypatch.setenv("FANART_TV_CLIENT_KEY", "  ")
    monkeypatch.delenv("TMDB_API_KEY", raising=False)
    keys = get_env_api_keys(build_keys_path=build_file)
    assert keys == {
        "fanart_tv_api_key": "baked-fanart",
        "fanart_tv_client_key": "baked-client",
        "tmdb_api_key": "baked-tmdb",
    }

    # Explicit non-empty runtime env overrides baked value
    monkeypatch.setenv("TMDB_API_KEY", "runtime-tmdb")
    keys2 = get_env_api_keys(build_keys_path=build_file)
    assert keys2["tmdb_api_key"] == "runtime-tmdb"
    assert keys2["fanart_tv_api_key"] == "baked-fanart"

    # Missing build file returns empty strings cleanly when runtime env is unset
    monkeypatch.delenv("TMDB_API_KEY", raising=False)
    assert get_env_api_keys(build_keys_path=tmp_path / "missing.json") == {
        "fanart_tv_api_key": "",
        "fanart_tv_client_key": "",
        "tmdb_api_key": "",
    }


def test_default_baked_keys_never_exposed_in_public_settings_or_db(tmp_path: Path, monkeypatch):
    build_file = tmp_path / "build_api_keys.json"
    build_file.write_text(
        json.dumps(
            {
                "fanart_tv_api_key": "baked-fanart-9876",
                "fanart_tv_client_key": "baked-client-5432",
                "tmdb_api_key": "baked-tmdb-1111",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("app.config._BUILD_API_KEYS_FILE", build_file)
    monkeypatch.setenv("FANART_TV_API_KEY", "")
    monkeypatch.setenv("FANART_TV_CLIENT_KEY", "")
    monkeypatch.setenv("TMDB_API_KEY", "")

    store = AppStore(tmp_path / "app.db")

    # Internal settings still resolve baked keys for artwork fetching
    internal = store.get_settings()
    assert internal.fanart_tv_api_key == "baked-fanart-9876"
    assert internal.fanart_tv_client_key == "baked-client-5432"
    assert internal.tmdb_api_key == "baked-tmdb-1111"

    # Public settings MUST NOT expose or indicate baked default keys
    pub = store.get_public_settings()
    assert pub.has_fanart_tv_api_key is False
    assert pub.has_fanart_tv_client_key is False
    assert pub.has_tmdb_api_key is False
    assert pub.fanart_tv_api_key_masked == ""
    assert pub.fanart_tv_client_key_masked == ""
    assert pub.tmdb_api_key_masked == ""
    assert "baked-" not in pub.model_dump_json()

    # Updating unrelated settings must NEVER write baked default keys into SQLite
    store.update_settings(SettingsUpdateRequest(safety_margin_percent=3.0))
    raw_stored = store._load_stored_settings_dict()
    assert raw_stored["fanart_tv_api_key"] == ""
    assert raw_stored["fanart_tv_client_key"] == ""
    assert raw_stored["tmdb_api_key"] == ""
    pub_after_unrelated = store.get_public_settings()
    assert pub_after_unrelated.has_fanart_tv_api_key is False
    assert pub_after_unrelated.has_tmdb_api_key is False

    # Entering a user's own key exposes ONLY that user key (masked), leaving untouched keys hidden
    store.update_settings(SettingsUpdateRequest(fanart_tv_api_key="my-own-key-7777"))
    pub_after_user = store.get_public_settings()
    assert pub_after_user.has_fanart_tv_api_key is True
    assert pub_after_user.fanart_tv_api_key_masked == "••••7777"
    assert pub_after_user.has_fanart_tv_client_key is False
    assert pub_after_user.fanart_tv_client_key_masked == ""
    assert pub_after_user.has_tmdb_api_key is False
    assert pub_after_user.tmdb_api_key_masked == ""

    # Error redaction strips URL api_key params and literal secret values
    err = _redact_secrets(
        "Request failed for https://api.themoviedb.org/3/tv/1?api_key=baked-tmdb-1111&lang=en using baked-fanart-9876",
        internal,
    )
    assert "baked-tmdb-1111" not in err
    assert "baked-fanart-9876" not in err
    assert "api_key=[REDACTED]" in err


def test_default_print_preset_persists_and_clears_across_reopen(tmp_path: Path):
    db_path = tmp_path / "app.db"
    store1 = AppStore(db_path)
    assert store1.get_settings().default_print_preset_id is None

    store1.update_settings(SettingsUpdateRequest(default_print_preset_id="sticker_label"))
    assert store1.get_settings().default_print_preset_id == "sticker_label"

    # Re-opening store simulates restarting the app
    store2 = AppStore(db_path)
    assert store2.get_settings().default_print_preset_id == "sticker_label"
    assert store2.get_public_settings().default_print_preset_id == "sticker_label"

    # Explicitly setting None clears back to Auto by Disc Type
    store2.update_settings(SettingsUpdateRequest(default_print_preset_id=None))
    store3 = AppStore(db_path)
    assert store3.get_settings().default_print_preset_id is None


def test_save_exports_to_cd_defaults_true_and_respects_explicit_false(tmp_path: Path):
    import json
    import sqlite3

    db_path = tmp_path / "app.db"
    store = AppStore(db_path)
    assert store.get_settings().save_exports_to_cd_folder is True
    assert store.get_public_settings().save_exports_to_cd_folder is True

    # Simulate legacy app.db without _custom_save_exports marker
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value_json, updated_at) VALUES ('app_settings', ?, '2026-01-01T00:00:00Z')",
            (json.dumps({"save_exports_to_cd_folder": False}),),
        )
    migrated_store = AppStore(db_path)
    assert migrated_store.get_settings().save_exports_to_cd_folder is True

    # Unrelated update keeps save_exports_to_cd_folder defaulted to True
    migrated_store.update_settings(SettingsUpdateRequest(safety_margin_percent=1.5))
    assert migrated_store.get_settings().save_exports_to_cd_folder is True

    # Explicit user opt-out is persisted across reopens and subsequent unrelated updates
    migrated_store.update_settings(SettingsUpdateRequest(save_exports_to_cd_folder=False))
    reopened = AppStore(db_path)
    assert reopened.get_settings().save_exports_to_cd_folder is False
    reopened.update_settings(SettingsUpdateRequest(safety_margin_percent=2.0))
    assert reopened.get_settings().save_exports_to_cd_folder is False
