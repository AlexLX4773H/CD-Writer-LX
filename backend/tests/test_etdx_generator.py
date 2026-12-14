import io
import json
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw

from app.db.store import AppSettings
from app.models.library import AnimeFranchise, ArtworkInfo, EpisodeItem, LibraryIndex, SeasonEntry
from app.models.planner import DiscSegment, PlannedDisc
from app.services.etdx_generator import build_default_cover_config, generate_etdx_bytes


def _make_art(dir_path: Path, name: str, bg_color: tuple[int, int, int], logo_color: tuple[int, int, int]) -> tuple[str, str]:
    dir_path.mkdir(parents=True, exist_ok=True)
    bg_path = dir_path / f"{name}.jpg"
    logo_path = dir_path / f"{name}.png"
    Image.new("RGB", (2000, 3000), bg_color).save(bg_path)
    logo = Image.new("RGBA", (800, 310), (0, 0, 0, 0))
    draw = ImageDraw.Draw(logo)
    draw.rectangle([50, 50, 750, 260], fill=(*logo_color, 255))
    logo.save(logo_path)
    return (str(bg_path), str(logo_path))


def _make_fr(fid: str, title: str, bg: str, logo: str, snum: int = 1) -> AnimeFranchise:
    ep = EpisodeItem(
        id=f"{fid}_e1",
        filename=f"{title} - 01.mkv",
        relative_path=f"Anime_1/{title}/{title} - 01.mkv",
        container_path=f"/media/anime/Anime_1/{title}/{title} - 01.mkv",
        size_bytes=500_000_000,
        mtime="2026-01-01 00:00:00",
        episode_number=1.0,
        season_number=snum,
    )
    season = SeasonEntry(
        id=f"{fid}_s{snum}",
        franchise_id=fid,
        bucket="Anime_1",
        folder_name=title,
        relative_dir=f"Anime_1/{title}",
        container_dir=f"/media/anime/Anime_1/{title}",
        primary_title=title,
        season_number=snum,
        kind="season",
        episodes=[ep],
        total_size_bytes=500_000_000,
        episode_count=1,
        artwork=ArtworkInfo(background_jpg=bg, logo_png=logo, source="local_cd", bg_dimensions=(2000, 3000), logo_dimensions=(800, 310)),
    )
    return AnimeFranchise(
        id=fid,
        primary_title=title,
        display_name=title,
        seasons=[season],
        total_size_bytes=500_000_000,
        total_episodes=1,
        has_poster=True,
        has_logo=True,
    )


def test_etdx_dl001_and_dl007_side_aware_colors(tmp_path: Path):
    settings = AppSettings()
    bg1, logo1 = _make_art(tmp_path / "art1", "paladin", (20, 30, 50), (220, 40, 40))
    bg2, logo2 = _make_art(tmp_path / "art2", "toradora", (40, 20, 50), (30, 180, 90))
    f1 = _make_fr("f1", "Faraway Paladin", bg1, logo1)
    f2 = _make_fr("f2", "Toradora", bg2, logo2)
    lib = LibraryIndex(scanned_at="2026-01-01T00:00:00Z", container_root="/media/anime", franchises=[f1, f2])

    # Single-anime DL_001 with dynamic 2000x3000 TMDB scaling
    disc1 = PlannedDisc(
        disc_index=1,
        media_type="DVD",
        usable_capacity_bytes=4_620_000_000,
        used_bytes=500_000_000,
        remaining_bytes=4_120_000_000,
        fill_percent=10.8,
        segments=[
            DiscSegment(
                franchise_id="f1",
                franchise_name="Faraway Paladin",
                season_id="f1_s1",
                season_folder_name="Faraway Paladin",
                season_relative_dir="Anime_1/Faraway Paladin",
                season_container_dir="/media/anime/Anime_1/Faraway Paladin",
                season_mtime="2026-01-01 00:00:00",
                season_number=1,
                kind="season",
                episodes=f1.seasons[0].episodes,
                segment_size_bytes=500_000_000,
                is_partial_season=True,
                ep_start=1.0,
                ep_end=8.0,
            )
        ],
        distinct_franchises=["f1"],
        suggested_label_text={"f1": "1.1 - 1.8"},
    )
    cover1 = build_default_cover_config(disc1, lib, settings)
    assert cover1.template_id == "DL_001"
    # Scale for 2000x3000 poster on 1701x1701 canvas: max(1701/2000, 1701/3000) = 0.8505
    assert abs(cover1.photos[0].scale - 0.8505) < 0.001
    raw1 = generate_etdx_bytes(cover1)
    with zipfile.ZipFile(io.BytesIO(raw1)) as zf:
        names = zf.namelist()
        assert "page.json" in names
        assert "projectInfo.json" in names
        assert "MasterTemplate/_info.json" in names
        page_id = json.loads(zf.read("page.json").decode("utf-8"))[0]
        info = json.loads(zf.read(f"{page_id}/_info.json").decode("utf-8"))
        assert info["id"] == "DL_001"
        assert info["editedPaperSize"]["messages"][0]["content"] == "1.1 - 1.8"
        assert info["editedPaperSize"]["photos"][0]["imagepath"].count("\\") == 1

    # Dual-anime DL_007 with side-aware text colors
    disc2 = PlannedDisc(
        disc_index=2,
        media_type="DVD",
        usable_capacity_bytes=4_620_000_000,
        used_bytes=1_000_000_000,
        remaining_bytes=3_620_000_000,
        fill_percent=21.6,
        segments=[
            DiscSegment(
                franchise_id="f1",
                franchise_name="Faraway Paladin",
                season_id="f1_s1",
                season_folder_name="Faraway Paladin",
                season_relative_dir="Anime_1/Faraway Paladin",
                season_container_dir="/media/anime/Anime_1/Faraway Paladin",
                season_mtime="2026-01-01 00:00:00",
                season_number=1,
                kind="season",
                episodes=f1.seasons[0].episodes,
                segment_size_bytes=500_000_000,
                is_partial_season=True,
                ep_start=9.0,
                ep_end=12.0,
            ),
            DiscSegment(
                franchise_id="f2",
                franchise_name="Toradora",
                season_id="f2_s1",
                season_folder_name="Toradora",
                season_relative_dir="Anime_1/Toradora",
                season_container_dir="/media/anime/Anime_1/Toradora",
                season_mtime="2026-01-01 00:00:00",
                season_number=1,
                kind="season",
                episodes=f2.seasons[0].episodes,
                segment_size_bytes=500_000_000,
                is_partial_season=False,
                ep_start=1.0,
                ep_end=1.0,
            ),
        ],
        distinct_franchises=["f1", "f2"],
        suggested_label_text={"f1": "1.9 - 1.12", "f2": "Season 2"},
    )
    cover2 = build_default_cover_config(disc2, lib, settings)
    assert cover2.template_id == "DL_007"
    assert len(cover2.messages) == 2
    left_msg, right_msg = cover2.messages[0], cover2.messages[1]
    assert left_msg.center[0] < 0 and right_msg.center[0] > 0
    # Left color comes from red logo1, right color comes from green logo2
    assert left_msg.color[0] > 180 and left_msg.color[1] < 80
    assert right_msg.color[1] > 140 and right_msg.color[0] < 80

    raw2 = generate_etdx_bytes(cover2)
    with zipfile.ZipFile(io.BytesIO(raw2)) as zf:
        page_id = json.loads(zf.read("page.json").decode("utf-8"))[0]
        info = json.loads(zf.read(f"{page_id}/_info.json").decode("utf-8"))
        assert info["id"] == "DL_007"
        assert len(info["editedPaperSize"]["imageFrames"]) == 2
        assert info["editedPaperSize"]["sender"]["show"] is True
        assert len(info["editedPaperSize"]["photos"]) == 4
