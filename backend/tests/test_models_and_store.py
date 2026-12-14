from pathlib import Path

from app.config import MEDIA_SPECS, resolve_non_destructive_cd_target
from app.db.store import AppStore, SettingsUpdateRequest
from app.models.cover import CoverConfig
from app.models.library import AnimeFranchise, EpisodeItem, ExternalIds, LibraryIndex, SeasonEntry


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
