import io
import json
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw

from app.db.store import AppSettings
from app.models.cover import PhotoLayer
from app.models.library import AnimeFranchise, ArtworkInfo, EpisodeItem, LibraryIndex, SeasonEntry
from app.models.planner import DiscSegment, PlannedDisc
from app.services.etdx_generator import (
    SD_BADGE_TOKEN,
    build_default_cover_config,
    generate_etdx_bytes,
    get_sd_badge_path,
    render_disc_print_png,
)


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
    # Single-image DL_001 sets portrait poster X Size == outer_diameter_mm (118.0 mm)
    px_per_mm = 1701.0 / 120.0
    x_mm = (2000 * cover1.photos[0].scale) / px_per_mm
    assert abs(x_mm - 118.0) < 0.05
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
    # Double-image DL_007 sets portrait poster Y Size == outer_diameter_mm (118.0 mm)
    for bg_layer in [p for p in cover2.photos if p.role == "background"]:
        y_mm = (3000 * bg_layer.scale) / px_per_mm
        assert abs(y_mm - 118.0) < 0.05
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


def test_print_presets_and_render_120mm_png(tmp_path: Path):
    settings = AppSettings()
    assert [p.name for p in settings.print_presets] == ["Hp DVD", "Sticker Label", "Verb BD", "Verb CD"]

    bg, logo = _make_art(tmp_path / "art_png", "sample", (40, 90, 140), (240, 200, 60))
    fr = _make_fr("f1", "Sample Show", bg, logo)
    lib = LibraryIndex(scanned_at="2026-01-01T00:00:00Z", container_root="/media/anime", franchises=[fr])

    disc_bd = PlannedDisc(
        disc_index=1,
        media_type="BD",
        usable_capacity_bytes=24_200_000_000,
        used_bytes=500_000_000,
        remaining_bytes=23_700_000_000,
        fill_percent=2.1,
        segments=[
            DiscSegment(
                franchise_id="f1",
                franchise_name="Sample Show",
                season_id="f1_s1",
                season_folder_name="Sample Show",
                season_relative_dir="Anime_1/Sample Show",
                season_container_dir="/media/anime/Anime_1/Sample Show",
                season_mtime="2026-01-01 00:00:00",
                season_number=1,
                kind="season",
                episodes=fr.seasons[0].episodes,
                segment_size_bytes=500_000_000,
            ep_start=1.0,
            ep_end=1.0,
            )
        ],
        distinct_franchises=["f1"],
        suggested_label_text={"f1": None},
    )
    cover = build_default_cover_config(disc_bd, lib, settings)
    assert cover.print_preset_id == "verb_bd"
    assert cover.inner_diameter_mm == 22.0
    assert cover.outer_diameter_mm == 118.0

    # Render with Sticker Label (20 / 118 mm)
    cover.print_preset_id = "sticker_label"
    cover.inner_diameter_mm = 20.0
    cover.outer_diameter_mm = 118.0
    png_bytes = render_disc_print_png(cover)
    with Image.open(io.BytesIO(png_bytes)) as img:
        assert img.size == (1701, 1701)
        assert img.mode == "RGBA"
        # Center pixel (850, 850) must be transparent (inside 20mm hub)
        assert img.getpixel((850, 850))[3] == 0
        # Outer corner (5, 5) and outer rim beyond 118mm (850, 2) must be transparent
        assert img.getpixel((5, 5))[3] == 0
        assert img.getpixel((850, 2))[3] == 0
        # Printable ring pixel (e.g. halfway out at x=850, y=350) must be opaque
        assert img.getpixel((850, 350))[3] == 255


def test_bd_badge_and_uncensored_u_overlays(tmp_path: Path):
    settings = AppSettings()
    bg, logo = _make_art(tmp_path / "art_u", "iya", (30, 30, 50), (220, 120, 170))
    fr = _make_fr("f_u", "Iya na Kao", bg, logo)
    fr.is_uncensored = True
    fr.seasons[0].is_uncensored = True
    lib = LibraryIndex(scanned_at="2026-01-01T00:00:00Z", container_root="/media/anime", franchises=[fr])

    disc = PlannedDisc(
        disc_index=1,
        media_type="BD",
        usable_capacity_bytes=24_200_000_000,
        used_bytes=500_000_000,
        remaining_bytes=23_700_000_000,
        fill_percent=2.1,
        segments=[
            DiscSegment(
                franchise_id="f_u",
                franchise_name="Iya na Kao",
                season_id="f_u_s1",
                season_folder_name="Iya na Kao U",
                season_relative_dir="Anime_1/Iya na Kao U",
                season_container_dir="/media/anime/Anime_1/Iya na Kao U",
                season_mtime="2026-01-01 00:00:00",
                season_number=1,
                kind="season",
                episodes=fr.seasons[0].episodes,
                segment_size_bytes=500_000_000,
                ep_start=1.0,
                ep_end=1.0,
                is_uncensored=True,
            )
        ],
        distinct_franchises=["f_u"],
        suggested_label_text={"f_u": "Season- 1"},
        has_uncensored=True,
    )
    cover = build_default_cover_config(disc, lib, settings)
    bd_layers = [p for p in cover.photos if p.slot_id == "bd_badge"]
    assert len(bd_layers) == 1
    assert bd_layers[0].center == [0.0, 250.0]
    assert abs(bd_layers[0].scale - 0.111) < 1e-6

    u_layers = [m for m in cover.messages if m.layer_id == "uncensored_u"]
    assert len(u_layers) == 1
    u = u_layers[0]
    assert u.content == "U"
    assert u.font_name == "Pristina"
    assert u.font_size == 30.0
    assert u.color == [245, 153, 185, 255]
    assert u.outline_color == [0, 0, 0, 255]
    assert u.size == [212, 212]
    assert u.center == [531.39, 0.0]

    raw_etdx = generate_etdx_bytes(cover)
    with zipfile.ZipFile(io.BytesIO(raw_etdx)) as zf:
        names = zf.namelist()
        assert any(n.endswith("Blu-ray_Disc.svg.png") for n in names)
        page_id = json.loads(zf.read("page.json").decode("utf-8"))[0]
        info = json.loads(zf.read(f"{page_id}/_info.json").decode("utf-8"))
        assert any(m["content"] == "U" and m["fontInfo"]["color"] == [245, 153, 185, 255] for m in info["editedPaperSize"]["messages"])

    png_bytes = render_disc_print_png(cover)
    assert png_bytes.startswith(b"\x89PNG")


def test_sd_badge_asset_and_manual_render(tmp_path: Path):
    sd_path = get_sd_badge_path()
    assert sd_path is not None and sd_path.is_file()

    settings = AppSettings()
    bg, logo = _make_art(tmp_path / "art_sd", "sdshow", (20, 40, 80), (220, 220, 220))
    fr = _make_fr("f_sd", "SD Show", bg, logo)
    lib = LibraryIndex(scanned_at="2026-01-01T00:00:00Z", container_root="/media/anime", franchises=[fr])

    disc = PlannedDisc(
        disc_index=1,
        media_type="DVD",
        usable_capacity_bytes=4_620_000_000,
        used_bytes=500_000_000,
        remaining_bytes=4_120_000_000,
        fill_percent=10.8,
        segments=[
            DiscSegment(
                franchise_id="f_sd",
                franchise_name="SD Show",
                season_id="f_sd_s1",
                season_folder_name="SD Show",
                season_relative_dir="Anime_1/SD Show",
                season_container_dir="/media/anime/Anime_1/SD Show",
                season_mtime="2026-01-01 00:00:00",
                season_number=1,
                kind="season",
                episodes=fr.seasons[0].episodes,
                segment_size_bytes=500_000_000,
                ep_start=1.0,
                ep_end=1.0,
            )
        ],
        distinct_franchises=["f_sd"],
        suggested_label_text={"f_sd": None},
    )
    cover = build_default_cover_config(disc, lib, settings)
    assert not any(p.slot_id == "sd_badge" for p in cover.photos)

    cover.photos.append(
        PhotoLayer(
            slot_id="sd_badge",
            role="badge",
            side="full",
            franchise_id="",
            image_path=SD_BADGE_TOKEN,
            filename="sd-icon.png",
            originalsize=[512, 512],
            center=[0.0, 410.0],
            scale=0.28,
            zindex=1004,
        )
    )
    raw_etdx = generate_etdx_bytes(cover)
    with zipfile.ZipFile(io.BytesIO(raw_etdx)) as zf:
        assert any(name.endswith("/sd-icon.png") for name in zf.namelist())

    png_bytes = render_disc_print_png(cover)
    assert png_bytes.startswith(b"\x89PNG")


def test_non_uniform_scale_y_renders_and_exports_cleanly(tmp_path: Path):
    settings = AppSettings()
    bg, logo = _make_art(tmp_path / "art_stretch", "stretch", (30, 50, 70), (200, 180, 60))
    fr = _make_fr("f_s", "Stretch Show", bg, logo)
    lib = LibraryIndex(scanned_at="2026-01-01T00:00:00Z", container_root="/media/anime", franchises=[fr])

    disc = PlannedDisc(
        disc_index=1,
        media_type="DVD",
        usable_capacity_bytes=4_620_000_000,
        used_bytes=500_000_000,
        remaining_bytes=4_120_000_000,
        fill_percent=10.8,
        segments=[
            DiscSegment(
                franchise_id="f_s",
                franchise_name="Stretch Show",
                season_id="f_s_s1",
                season_folder_name="Stretch Show",
                season_relative_dir="Anime_1/Stretch Show",
                season_container_dir="/media/anime/Anime_1/Stretch Show",
                season_mtime="2026-01-01 00:00:00",
                season_number=1,
                kind="season",
                episodes=fr.seasons[0].episodes,
                segment_size_bytes=500_000_000,
                ep_start=1.0,
                ep_end=1.0,
            )
        ],
        distinct_franchises=["f_s"],
        suggested_label_text={"f_s": None},
    )
    cover = build_default_cover_config(disc, lib, settings)
    logo_layer = next(p for p in cover.photos if p.role == "logo")
    logo_layer.scale = 0.5
    logo_layer.scale_y = 0.25

    raw_etdx = generate_etdx_bytes(cover)
    with zipfile.ZipFile(io.BytesIO(raw_etdx)) as zf:
        page_id = json.loads(zf.read("page.json").decode("utf-8"))[0]
        info = json.loads(zf.read(f"{page_id}/_info.json").decode("utf-8"))
        exported_logo = info["editedPaperSize"]["photos"][1]
        assert exported_logo["originalsize"] == [400, 78]  # round(800*0.5) x round(310*0.25)
        assert exported_logo["scale"] == 1.0

    png_bytes = render_disc_print_png(cover)
    assert png_bytes.startswith(b"\x89PNG")


def test_sd_badge_asset_and_manual_render(tmp_path: Path):
    sd_path = get_sd_badge_path()
    assert sd_path is not None and sd_path.is_file()

    settings = AppSettings()
    bg, logo = _make_art(tmp_path / "art_sd", "sdshow", (20, 40, 80), (220, 220, 220))
    fr = _make_fr("f_sd", "SD Show", bg, logo)
    lib = LibraryIndex(scanned_at="2026-01-01T00:00:00Z", container_root="/media/anime", franchises=[fr])

    disc = PlannedDisc(
        disc_index=1,
        media_type="DVD",
        usable_capacity_bytes=4_620_000_000,
        used_bytes=500_000_000,
        remaining_bytes=4_120_000_000,
        fill_percent=10.8,
        segments=[
            DiscSegment(
                franchise_id="f_sd",
                franchise_name="SD Show",
                season_id="f_sd_s1",
                season_folder_name="SD Show",
                season_relative_dir="Anime_1/SD Show",
                season_container_dir="/media/anime/Anime_1/SD Show",
                season_mtime="2026-01-01 00:00:00",
                season_number=1,
                kind="season",
                episodes=fr.seasons[0].episodes,
                segment_size_bytes=500_000_000,
                ep_start=1.0,
                ep_end=1.0,
            )
        ],
        distinct_franchises=["f_sd"],
        suggested_label_text={"f_sd": None},
    )
    cover = build_default_cover_config(disc, lib, settings)
    assert not any(p.slot_id == "sd_badge" for p in cover.photos)

    cover.photos.append(
        PhotoLayer(
            slot_id="sd_badge",
            role="badge",
            side="full",
            franchise_id="",
            image_path=SD_BADGE_TOKEN,
            filename="sd-icon.png",
            originalsize=[512, 512],
            center=[0.0, 410.0],
            scale=0.28,
            zindex=1004,
        )
    )
    raw_etdx = generate_etdx_bytes(cover)
    with zipfile.ZipFile(io.BytesIO(raw_etdx)) as zf:
        assert any(name.endswith("/sd-icon.png") for name in zf.namelist())

    png_bytes = render_disc_print_png(cover)
    assert png_bytes.startswith(b"\x89PNG")


def test_etdx_normalizes_mismatched_originalsize_and_non_jpeg_poster(tmp_path: Path):
    from PIL import Image
    from app.models.cover import CoverConfig, PhotoLayer

    art_dir = tmp_path / "art_multi"
    art_dir.mkdir(parents=True)
    poster_png = art_dir / "poster 2 (alt).png"
    logo_png = art_dir / "logo.png"
    Image.new("RGBA", (1200, 1800), (180, 90, 60, 255)).save(poster_png, format="PNG")
    Image.new("RGBA", (800, 300), (240, 240, 240, 255)).save(logo_png, format="PNG")

    cover = CoverConfig(
        disc_index=1,
        template_id="DL_001",
        inner_diameter_mm=20.0,
        outer_diameter_mm=118.0,
        featured_franchise_ids=["f1"],
        photos=[
            PhotoLayer(
                slot_id="bg_full",
                role="background",
                side="full",
                franchise_id="f1",
                image_path=str(poster_png),
                filename="poster 2 (alt).png",
                originalsize=[1000, 1426],  # stale dims from prior poster
                center=[0.0, 0.0],
                scale=1.5,
                zindex=1001,
            ),
            PhotoLayer(
                slot_id="logo_full",
                role="logo",
                side="full",
                franchise_id="f1",
                image_path=str(logo_png),
                filename="logo.png",
                originalsize=[800, 300],
                center=[0.0, 280.0],
                scale=0.8,
                zindex=1002,
            ),
        ],
    )

    raw_etdx = generate_etdx_bytes(cover)
    with zipfile.ZipFile(io.BytesIO(raw_etdx)) as zf:
        page_id = json.loads(zf.read("page.json").decode("utf-8"))[0]
        info = json.loads(zf.read(f"{page_id}/_info.json").decode("utf-8"))
        bg_entry = info["editedPaperSize"]["photos"][0]
        assert bg_entry["originalsize"] == [1200, 1800]
        assert bg_entry["crop"]["rect"] == [0, 0, 1199, 1799]
        assert "frameIndex" not in bg_entry["crop"]
        assert abs(bg_entry["scale"] - (1.5 * 1000 / 1200)) < 1e-4
        zip_rel = bg_entry["imagepath"].replace("\\", "/")
        assert zip_rel.endswith(".jpg")
        assert "(" not in zip_rel and ")" not in zip_rel

        embedded_bg = zf.read(f"{page_id}/{zip_rel}")
        with Image.open(io.BytesIO(embedded_bg)) as img:
            assert img.format == "JPEG"
            assert img.mode == "RGB"
            assert img.size == (1200, 1800)


def test_build_etdx_filename_shortens_long_titles_with_initials(tmp_path: Path):
    from app.services.etdx_generator import build_etdx_filename

    bg1, logo1 = _make_art(tmp_path / "e_art1", "a", (20, 30, 50), (220, 40, 40))
    bg2, logo2 = _make_art(tmp_path / "e_art2", "b", (30, 20, 50), (40, 220, 90))
    bg3, logo3 = _make_art(tmp_path / "e_art3", "c", (50, 20, 30), (90, 40, 220))
    f1 = _make_fr("f1", "Love Unseen Beneath the Clear Night Sky (Toumei na Yoru)", bg1, logo1)
    f2 = _make_fr("f2", "Parallel World Pharmacy (Isekai Yakkyoku)", bg2, logo2)
    f3 = _make_fr("f3", "Alderamin on the Sky (Nejimaki)", bg3, logo3)
    lib = LibraryIndex(scanned_at="2026-01-01T00:00:00Z", container_root="/media/anime", franchises=[f1, f2, f3])

    disc = PlannedDisc(
        disc_index=1,
        media_type="DVD",
        usable_capacity_bytes=4_620_000_000,
        used_bytes=1_000_000_000,
        remaining_bytes=3_620_000_000,
        fill_percent=21.6,
        segments=[],
        distinct_franchises=["f1", "f2", "f3"],
        suggested_label_text={"f1": None, "f2": None, "f3": None},
    )
    assert build_etdx_filename(disc, total_discs=1, library=lib) == "LUBTCNS + PWP + AOTS [Disc 1 of 1].etdx"
    custom_disc = disc.model_copy(update={"custom_disc_name": "Isekai Trio Cover"})
    assert build_etdx_filename(custom_disc, total_discs=1, library=lib) == "Isekai Trio Cover.etdx"


def test_etdx_dl007_normalizes_framed_background_dpi_to_96_and_logo_scale_is_independent(tmp_path: Path):
    from PIL import ImageCms
    from app.models.cover import CoverConfig

    art_dir = tmp_path / "art_dpi"
    art_dir.mkdir(parents=True)

    bg_300 = art_dir / "poster_300.jpg"
    bg_72 = art_dir / "poster_72.jpg"
    logo_300 = art_dir / "logo_300.png"

    srgb_icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    img_300 = Image.new("RGB", (1000, 1426), (40, 160, 80))
    exif_300 = img_300.getexif()
    exif_300[274] = 1
    exif_300[282] = 300.0
    exif_300[283] = 300.0
    exif_300[296] = 2
    img_300.save(bg_300, format="JPEG", quality=95, dpi=(300, 300), exif=exif_300.tobytes(), icc_profile=srgb_icc)

    img_72 = Image.new("RGB", (1000, 1426), (60, 90, 180))
    exif_72 = img_72.getexif()
    exif_72[282] = 72.0
    exif_72[283] = 72.0
    exif_72[296] = 2
    img_72.save(bg_72, format="JPEG", quality=95, dpi=(72, 72), exif=exif_72.tobytes())

    Image.new("RGBA", (800, 310), (220, 40, 120, 255)).save(logo_300, format="PNG", dpi=(300, 300))
    raw_logo_bytes = logo_300.read_bytes()

    cover = CoverConfig(
        disc_index=1,
        template_id="DL_007",
        inner_diameter_mm=20.0,
        outer_diameter_mm=118.0,
        featured_franchise_ids=["f1", "f2"],
        photos=[
            PhotoLayer(
                slot_id="bg_left",
                role="background",
                side="left",
                franchise_id="f1",
                image_path=str(bg_300),
                filename="poster_300.jpg",
                originalsize=[1000, 1426],
                center=[-410.0, 0.0],
                scale=1.172966,
                zindex=100,
                frame_index=1,
            ),
            PhotoLayer(
                slot_id="bg_right",
                role="background",
                side="right",
                franchise_id="f2",
                image_path=str(bg_72),
                filename="poster_72.jpg",
                originalsize=[1000, 1426],
                center=[435.0, 0.0],
                scale=1.172966,
                zindex=100,
                frame_index=2,
            ),
            PhotoLayer(
                slot_id="logo_right",
                role="logo",
                side="right",
                franchise_id="f2",
                image_path=str(logo_300),
                filename="logo_300.png",
                originalsize=[800, 310],
                center=[300.0, -560.0],
                scale=0.64,
                zindex=1001,
            ),
        ],
    )

    raw_etdx = generate_etdx_bytes(cover)
    with zipfile.ZipFile(io.BytesIO(raw_etdx)) as zf:
        page_id = json.loads(zf.read("page.json").decode("utf-8"))[0]
        info = json.loads(zf.read(f"{page_id}/_info.json").decode("utf-8"))
        photos = info["editedPaperSize"]["photos"]
        assert len(photos) == 3

        for idx in (0, 1):
            entry = photos[idx]
            assert entry["originalsize"] == [1000, 1426]
            assert abs(entry["scale"] - 1.172966) < 1e-6
            assert entry["frameIndex"] == idx + 1
            assert entry["crop"] == {}
            embedded = zf.read(f"{page_id}/{entry['imagepath'].replace(chr(92), '/')}")
            with Image.open(io.BytesIO(embedded)) as img:
                assert img.format == "JPEG"
                assert img.mode == "RGB"
                assert img.size == (1000, 1426)
                assert img.info.get("dpi") == (96, 96)
                assert img.info.get("jfif_density") == (96, 96)
                assert img.info.get("jfif_unit") == 1
                assert not dict(img.getexif())
                if idx == 0:
                    assert img.info.get("icc_profile") == srgb_icc

        # Unframed 300 DPI logo keeps modified scale and untouched raw PNG bytes
        logo_entry = photos[2]
        assert abs(logo_entry["scale"] - 0.64) < 1e-6
        assert zf.read(f"{page_id}/{logo_entry['imagepath'].replace(chr(92), '/')}") == raw_logo_bytes


def test_etdx_dl007_preserves_clean_96dpi_bytes_and_fixes_exif_orientation(tmp_path: Path):
    from app.models.cover import CoverConfig
    from app.services.etdx_generator import _image_dims

    art_dir = tmp_path / "art_clean_orient"
    art_dir.mkdir(parents=True)

    clean_96 = art_dir / "clean_96.jpg"
    Image.new("RGB", (1000, 1426), (30, 80, 130)).save(
        clean_96, format="JPEG", quality=95, subsampling=0, dpi=(96, 96)
    )
    clean_96_bytes = clean_96.read_bytes()

    # 1426x1000 raw pixels tagged with EXIF Orientation 6 (90° CW -> display 1000x1426)
    rotated = art_dir / "rotated.jpg"
    rot_img = Image.new("RGB", (1426, 1000), (190, 70, 50))
    rot_exif = rot_img.getexif()
    rot_exif[274] = 6
    rot_exif[282] = 300.0
    rot_exif[283] = 300.0
    rot_exif[296] = 2
    rot_img.save(rotated, format="JPEG", quality=95, dpi=(300, 300), exif=rot_exif.tobytes())

    assert _image_dims(str(rotated), (1000, 1426)) == [1000, 1426]

    cover = CoverConfig(
        disc_index=1,
        template_id="DL_007",
        inner_diameter_mm=20.0,
        outer_diameter_mm=118.0,
        featured_franchise_ids=["f1", "f2"],
        photos=[
            PhotoLayer(
                slot_id="bg_left",
                role="background",
                side="left",
                franchise_id="f1",
                image_path=str(clean_96),
                filename="clean_96.jpg",
                originalsize=[1000, 1426],
                center=[-410.0, 0.0],
                scale=1.172966,
                zindex=100,
                frame_index=1,
            ),
            PhotoLayer(
                slot_id="bg_right",
                role="background",
                side="right",
                franchise_id="f2",
                image_path=str(rotated),
                filename="rotated.jpg",
                originalsize=[1000, 1426],
                center=[435.0, 0.0],
                scale=1.172966,
                zindex=100,
                frame_index=2,
            ),
        ],
    )

    raw_etdx = generate_etdx_bytes(cover)
    with zipfile.ZipFile(io.BytesIO(raw_etdx)) as zf:
        page_id = json.loads(zf.read("page.json").decode("utf-8"))[0]
        info = json.loads(zf.read(f"{page_id}/_info.json").decode("utf-8"))
        photos = info["editedPaperSize"]["photos"]
        assert zf.read(f"{page_id}/{photos[0]['imagepath'].replace(chr(92), '/')}") == clean_96_bytes
        rot_entry = photos[1]
        assert rot_entry["originalsize"] == [1000, 1426]
        assert abs(rot_entry["scale"] - 1.172966) < 1e-6
        embedded_rot = zf.read(f"{page_id}/{rot_entry['imagepath'].replace(chr(92), '/')}")
        with Image.open(io.BytesIO(embedded_rot)) as img:
            assert img.size == (1000, 1426)
            assert img.info.get("dpi") == (96, 96)
            assert not dict(img.getexif())

    png_bytes = render_disc_print_png(cover)
    assert png_bytes.startswith(b"\x89PNG")
