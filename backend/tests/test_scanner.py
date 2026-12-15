from pathlib import Path

from PIL import Image

from app.models.library import AnimeRootMapping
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


def test_multi_root_scan_merges_franchises_and_per_season_art(tmp_path: Path):
    root1 = tmp_path / "drive_l"
    root2 = tmp_path / "drive_d"
    cfg_root = tmp_path / "config"

    s1_dir = root1 / "Dandadan"
    s1_dir.mkdir(parents=True)
    (s1_dir / "Dandadan - 01.mkv").write_bytes(b"1" * 1000)
    _make_img(s1_dir / "cd" / "poster.jpg", (1000, 1426), "RGB")
    _make_img(s1_dir / "cd" / "logo.png", (800, 310), "RGBA")

    s2_dir = root2 / "Dandadan Season 2"
    s2_dir.mkdir(parents=True)
    (s2_dir / "Dandadan S2 - 01.mkv").write_bytes(b"2" * 2000)
    _make_img(s2_dir / "cd" / "s2_poster.jpg", (1000, 1426), "RGB")
    _make_img(s2_dir / "cd" / "s2_poster_alt.jpg", (1000, 1426), "RGB")

    roots = [
        AnimeRootMapping(
            id="root_1",
            label="Drive L",
            container_path=str(root1),
            windows_host_root=r"L:\Anime\Anime_1",
        ),
        AnimeRootMapping(
            id="root_2",
            label="Drive D",
            container_path=str(root2),
            windows_host_root=r"D:\MoreAnime",
        ),
    ]
    lib = scan_library(root1, cfg_root, roots=roots)
    assert lib.total_franchises == 1
    assert lib.total_seasons == 2
    fr = lib.franchises[0]
    assert fr.total_size_bytes == 3000

    sn1, sn2 = fr.seasons
    assert sn1.source_windows_root == r"L:\Anime\Anime_1"
    assert sn2.source_windows_root == r"D:\MoreAnime"
    assert sn2.root_label == "Drive D"
    assert len(sn2.artwork.saved_posters) == 2
    assert sn2.artwork.inherited is True  # logo inherited from S1 while poster is local S2
    assert sn2.artwork.background_jpg and "s2_poster" in sn2.artwork.background_jpg


def test_unconventional_roman_part_level_and_no_fake_season_bucket(tmp_path: Path):
    p_s2 = parse_folder_name("Strike the Blood II")
    assert (p_s2.primary_title, p_s2.kind, p_s2.season_number) == ("Strike the Blood", "season", 2)

    p_s5 = parse_folder_name("Strike the Blood V")
    assert (p_s5.primary_title, p_s5.kind, p_s5.season_number) == ("Strike the Blood", "season", 5)

    p_ova = parse_folder_name("Strike the Blood OVA")
    assert p_ova.primary_title == "Strike the Blood"
    assert p_ova.kind == "ova"

    p_part = parse_folder_name("Dr. Stone Part 2")
    assert (p_part.primary_title, p_part.kind, p_part.season_number) == ("Dr. Stone", "season", 2)

    p_alt_sub = parse_folder_name("Nanatsu no Taizai (The Seven Deadly Sins) Mokushiroku no Yonkishi Season 2")
    assert p_alt_sub.primary_title == "Nanatsu no Taizai Mokushiroku no Yonkishi"
    assert p_alt_sub.alternate_title == "The Seven Deadly Sins"
    assert p_alt_sub.season_number == 2

    root = tmp_path / "anime"
    cfg = tmp_path / "config"

    for suffix in ["", " II", " III", " IV", " V", " OVA"]:
        d = root / f"Strike the Blood{suffix}"
        d.mkdir(parents=True)
        (d / f"ep{suffix or '1'}.mkv").write_bytes(b"a" * 1000)

    lvl1 = root / "Toaru Majutsu"
    lvl1.mkdir(parents=True)
    (lvl1 / "01.mkv").write_bytes(b"b" * 1000)
    lvl2 = root / "Toaru Majutsu Level 2"
    lvl2.mkdir(parents=True)
    (lvl2 / "01.mkv").write_bytes(b"c" * 1000)

    # Nested Season 1 / Season 2 subfolders inside an anime directory must NOT become fake titles
    rezero = root / "ReZERO -Starting Life in Another World- Break Time (ReZero Karakara Hajimeru Isekai Seikatsu)"
    (rezero / "Season 1").mkdir(parents=True)
    ((rezero / "Season 1") / "01.mkv").write_bytes(b"d" * 500)
    (rezero / "Season 2").mkdir(parents=True)
    ((rezero / "Season 2") / "01.mkv").write_bytes(b"e" * 500)

    lib = scan_library(root, cfg)
    titles = {f.primary_title for f in lib.franchises}
    assert "Season 1" not in titles
    assert "Season 2" not in titles
    assert "Strike the Blood" in titles
    assert "Toaru Majutsu" in titles

    stb = next(f for f in lib.franchises if f.primary_title == "Strike the Blood")
    assert len(stb.seasons) == 6

    tm = next(f for f in lib.franchises if f.primary_title == "Toaru Majutsu")
    assert len(tm.seasons) == 2

    rz = next(f for f in lib.franchises if "ReZERO" in f.primary_title)
    assert len(rz.seasons) == 1
    assert rz.total_episodes == 2
    assert [ep.season_number for ep in rz.seasons[0].episodes] == [1, 2]


def test_uncensored_trailing_capital_u_detection(tmp_path: Path):
    p_u1 = parse_folder_name("Aesthetica of a Rogue Hero (Hagure Yuusha no Aesthetica) U")
    assert p_u1.is_uncensored is True
    assert p_u1.primary_title == "Aesthetica of a Rogue Hero"
    assert p_u1.alternate_title == "Hagure Yuusha no Aesthetica"
    assert p_u1.season_number == 1

    p_u2 = parse_folder_name("Tales of Wedding Rings (Kekkon Yubiwa Monogatari) Season 2 U")
    assert p_u2.is_uncensored is True
    assert p_u2.primary_title == "Tales of Wedding Rings"
    assert p_u2.season_number == 2

    p_u3 = parse_folder_name("Show Name U Season 2")
    assert p_u3.is_uncensored is True
    assert p_u3.primary_title == "Show Name"
    assert p_u3.season_number == 2

    p_normal = parse_folder_name("Inu x Boku Secret Service")
    assert p_normal.is_uncensored is False

    root = tmp_path / "anime"
    cfg = tmp_path / "config"
    for folder in ["Iya na Kao U", "Iya na Kao Season 2 U", "Safe Show"]:
        d = root / folder
        d.mkdir(parents=True)
        (d / "01.mkv").write_bytes(b"z" * 1000)

    lib = scan_library(root, cfg)
    iya = next(f for f in lib.franchises if f.primary_title == "Iya na Kao")
    safe = next(f for f in lib.franchises if f.primary_title == "Safe Show")
    assert iya.is_uncensored is True
    assert len(iya.seasons) == 2
    assert all(s.is_uncensored for s in iya.seasons)
    assert safe.is_uncensored is False


def test_letter_seasons_and_unparenthesized_movie_grouping(tmp_path: Path):
    root = tmp_path / "anime"
    cfg = tmp_path / "config"

    # 1. Himouto! Umaru-chan: R Season 2, S Specials, and OVA (plus standalone R/T folder test on another show)
    for folder in [
        "Himouto! Umaru-chan",
        "Himouto! Umaru-chan OVA",
        "Himouto! Umaru-chan R Season 2",
        "Himouto! Umaru-chan S Specials",
        "Working",
        "Working R",
        "Working T",
    ]:
        d = root / folder
        d.mkdir(parents=True)
        (d / f"{folder} - 01.mkv").write_bytes(b"u" * 1000)
        (d / f"{folder} - 02.mkv").write_bytes(b"u" * 1000)

    # 2. Overlord + Overlord The Sacred Kingdom (single movie file) vs independent Overlord Pure Pure Pleiades (+ Fugitive Clementine)
    for folder, count in [
        ("Overlord", 2),
        ("Overlord Season 2", 2),
        ("Overlord The Sacred Kingdom", 1),
        ("Overlord Pure Pure Pleiades", 2),
        ("Overlord Pure Pure Pleiades Season 2", 2),
        ("Overlord Pure Pure Pleiades Fugitive Clementine", 3),
    ]:
        d = root / folder
        d.mkdir(parents=True)
        for i in range(1, count + 1):
            fname = f"{folder} (2024).mkv" if count == 1 else f"{folder} - {i:02d}.mkv"
            (d / fname).write_bytes(b"o" * 1000)

    # 3. Fullmetal Alchemist (+ movies/OVA) stays separate from Fullmetal Alchemist Brotherhood (+ OVA/4-koma)
    for folder, count in [
        ("Fullmetal Alchemist", 2),
        ("Fullmetal Alchemist The Conqueror of Shamballa", 1),
        ("Fullmetal Alchemist Premium OVA Collection", 2),
        ("Fullmetal Alchemist Brotherhood", 2),
        ("Fullmetal Alchemist Brotherhood OVA", 2),
        ("Fullmetal Alchemist Brotherhood 4-koma Theater", 2),
    ]:
        d = root / folder
        d.mkdir(parents=True)
        for i in range(1, count + 1):
            fname = f"{folder}.mkv" if count == 1 else f"{folder} - {i:02d}.mkv"
            (d / fname).write_bytes(b"f" * 1000)

    # 4. Medaka Box + Medaka Box Abnormal Season 2
    for folder in ["Medaka Box", "Medaka Box Abnormal Season 2"]:
        d = root / folder
        d.mkdir(parents=True)
        (d / f"{folder} - 01.mkv").write_bytes(b"m" * 1000)

    lib = scan_library(root, cfg)
    titles = {f.primary_title for f in lib.franchises}
    assert titles == {
        "Fullmetal Alchemist",
        "Fullmetal Alchemist Brotherhood",
        "Himouto! Umaru-chan",
        "Medaka Box",
        "Overlord",
        "Overlord Pure Pure Pleiades",
        "Working",
    }

    umaru = next(f for f in lib.franchises if f.primary_title == "Himouto! Umaru-chan")
    assert len(umaru.seasons) == 4
    r_season = next(s for s in umaru.seasons if s.folder_name == "Himouto! Umaru-chan R Season 2")
    s_spec = next(s for s in umaru.seasons if s.folder_name == "Himouto! Umaru-chan S Specials")
    assert (r_season.kind, r_season.season_number, r_season.special_subtitle) == ("season", 2, "R")
    assert (s_spec.kind, s_spec.special_subtitle) == ("special", "S")

    working = next(f for f in lib.franchises if f.primary_title == "Working")
    assert len(working.seasons) == 3
    assert [s.season_number for s in working.seasons] == [1, 2, 3]

    overlord = next(f for f in lib.franchises if f.primary_title == "Overlord")
    assert len(overlord.seasons) == 3
    sacred = next(s for s in overlord.seasons if "Sacred Kingdom" in s.folder_name)
    assert sacred.kind == "movie"
    assert sacred.special_subtitle == "The Sacred Kingdom"

    pleiades = next(f for f in lib.franchises if f.primary_title == "Overlord Pure Pure Pleiades")
    assert len(pleiades.seasons) == 3
    assert any(s.special_subtitle == "Fugitive Clementine" for s in pleiades.seasons)

    fma = next(f for f in lib.franchises if f.primary_title == "Fullmetal Alchemist")
    fmab = next(f for f in lib.franchises if f.primary_title == "Fullmetal Alchemist Brotherhood")
    assert len(fma.seasons) == 3
    assert len(fmab.seasons) == 3
    assert any(s.kind == "movie" and s.special_subtitle == "The Conqueror of Shamballa" for s in fma.seasons)
    assert any(s.kind == "ova" for s in fma.seasons)

    medaka = next(f for f in lib.franchises if f.primary_title == "Medaka Box")
    assert len(medaka.seasons) == 2
    assert medaka.seasons[1].season_number == 2
    assert medaka.seasons[1].special_subtitle == "Abnormal"
