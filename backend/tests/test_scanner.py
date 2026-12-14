from pathlib import Path

from PIL import Image

from app.services.scanner import parse_folder_name, scan_library


def _make_img(path: Path, size: tuple[int, int], mode: str = "RGB"):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new(mode, size, (100, 150, 200)).save(path)


def test_parse_folder_names():
    p1 = parse_folder_name("Dandadan")
    assert (p1.primary_title, p1.alternate_title, p1.kind, p1.season_number) == ("Dandadan", None, "season", 1)

    p2 = parse_folder_name("Dandadan Season 2")
    assert (p2.primary_title, p2.alternate_title, p2.kind, p2.season_number) == ("Dandadan", None, "season", 2)

    p3 = parse_folder_name("Mairimashita! Iruma-kun (Welcome to Demon School! Iruma-kun) Season 3")
    assert (p3.primary_title, p3.alternate_title, p3.kind, p3.season_number) == (
        "Mairimashita! Iruma-kun",
        "Welcome to Demon School! Iruma-kun",
        "season",
        3,
    )

    p4 = parse_folder_name("One Punch Man OVA")
    assert (p4.primary_title, p4.kind, p4.season_number) == ("One Punch Man", "ova", 90)

    p5 = parse_folder_name("Youjo Senki (Saga of Tanya the Evil) Movie")
    assert (p5.primary_title, p5.alternate_title, p5.kind, p5.season_number) == (
        "Youjo Senki",
        "Saga of Tanya the Evil",
        "movie",
        95,
    )


def test_scanner_grouping_cd_exclusion_empty_and_read_only(tmp_path: Path):
    anime_root = tmp_path / "anime"
    cfg_root = tmp_path / "config"
    anime_root.mkdir()
    cfg_root.mkdir()

    # Non-media root files ignored
    (anime_root / "anime.txt").write_text("listing", encoding="utf-8")

    b1 = anime_root / "Anime_1"
    b1.mkdir()

    # Youjo Senki S1 + S2 + Movie + Special subtitle + cd/
    ys1 = b1 / "Youjo Senki (Saga of Tanya the Evil)"
    ys1.mkdir()
    (ys1 / "[DKB] Youjo Senki - S01E01.mkv").write_bytes(b"a" * 1000)
    (ys1 / "[Kayoanime] Youjo Senki 1x02.mkv").write_bytes(b"b" * 2000)
    _make_img(ys1 / "cd" / "poster.jpg", (1000, 1426), "RGB")
    _make_img(ys1 / "cd" / "logo.png", (800, 310), "RGBA")

    ys2 = b1 / "Youjo Senki (Saga of Tanya the Evil) Season 2"
    ys2.mkdir()
    (ys2 / "Youjo Senki S2 - 01.mkv").write_bytes(b"c" * 1500)

    ymov = b1 / "Youjo Senki (Saga of Tanya the Evil) Movie"
    ymov.mkdir()
    (ymov / "Youjo Senki Movie.mkv").write_bytes(b"d" * 3000)

    ysp = b1 / "Youjo Senki (Saga of Tanya the Evil) Operation Desert Pasta"
    ysp.mkdir()
    (ysp / "Sabaku no Pasta Dai Sakusen.mkv").write_bytes(b"e" * 500)

    # Nested release folder + empty Language Options
    gf1 = b1 / "The 100 Girlfriends (Kimi no Koto)"
    nested = gf1 / "[neoDESU] 100 Girlfriends [Season 1]"
    (nested / "Language Options").mkdir(parents=True)
    (nested / "100 Girlfriends - 01.mkv").write_bytes(b"f" * 700)
    (nested / "100 Girlfriends - 03.mkv").write_bytes(b"g" * 700)

    gf2 = b1 / "The 100 Girlfriends (Kimi no Koto) Season 2"
    gf2.mkdir()  # empty!

    # Single movie with no Movie keyword in folder name
    yn = b1 / "Your Name (Kimi no Na wa)"
    yn.mkdir()
    (yn / "[Kayoanime] Kimi no Na Wa. (Your Name.) [BD 2160p 4K UHD].mkv").write_bytes(b"h" * 5000)

    snapshot_before = sorted(str(p.relative_to(anime_root)) for p in anime_root.rglob("*"))

    lib = scan_library(anime_root, cfg_root)

    # Hard condition check: scan did not add/remove/modify anything in anime_root
    snapshot_after = sorted(str(p.relative_to(anime_root)) for p in anime_root.rglob("*"))
    assert snapshot_before == snapshot_after

    assert lib.total_franchises == 3
    by_title = {f.primary_title: f for f in lib.franchises}

    ys = by_title["Youjo Senki"]
    assert [s.kind for s in ys.seasons] == ["season", "season", "movie", "special"]
    assert [s.season_number for s in ys.seasons] == [1, 2, 95, 92]
    assert ys.seasons[3].special_subtitle == "Operation Desert Pasta"
    # cd/ artwork sizes are NEVER included in media byte total
    assert ys.total_size_bytes == 1000 + 2000 + 1500 + 3000 + 500
    assert ys.seasons[0].artwork.source == "local_cd"
    assert ys.seasons[0].artwork.bg_dimensions == (1000, 1426)
    assert ys.seasons[1].artwork.inherited is True
    assert ys.seasons[1].artwork.logo_png == ys.seasons[0].artwork.logo_png

    gf = by_title["The 100 Girlfriends"]
    assert gf.seasons[0].has_missing_episodes is True
    assert gf.seasons[0].missing_episode_numbers == [2]
    assert gf.seasons[1].is_empty is True

    yn_fr = by_title["Your Name"]
    assert yn_fr.seasons[0].kind == "movie"
