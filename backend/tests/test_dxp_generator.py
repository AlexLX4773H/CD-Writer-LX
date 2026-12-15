import xml.etree.ElementTree as ET

from app.models.library import EpisodeItem
from app.models.planner import DiscSegment, PlannedDisc
from app.services.dxp_generator import generate_dxp_bytes, to_windows_path


def test_to_windows_path_translation():
    win = to_windows_path(
        "/media/anime/Anime_1/Dandadan/Dandadan - 01.mkv",
        "/media/anime",
        r"V:\Anime",
    )
    assert win == r"V:\Anime\Anime_1\Dandadan\Dandadan - 01.mkv"


def test_generate_dxp_matches_cdburnerxp_spec_and_escapes():
    eps = [
        EpisodeItem(
            id="e1",
            filename="Country Bumpkin & Sword - 01.mkv",
            relative_path="Anime_1/Country Bumpkin/[Erai-raws]/Country Bumpkin & Sword - 01.mkv",
            container_path="/media/anime/Anime_1/Country Bumpkin/[Erai-raws]/Country Bumpkin & Sword - 01.mkv",
            size_bytes=500_000_000,
            mtime="2026-07-10 23:06:44",
            episode_number=1.0,
            season_number=2,
        ),
        EpisodeItem(
            id="e2",
            filename='Katainaka "Special" - 02.mkv',
            relative_path="Anime_1/Country Bumpkin/[Judas]/Katainaka \"Special\" - 02.mkv",
            container_path="/media/anime/Anime_1/Country Bumpkin/[Judas]/Katainaka \"Special\" - 02.mkv",
            size_bytes=500_000_000,
            mtime="2026-07-18 00:34:22",
            episode_number=2.0,
            season_number=2,
        ),
    ]
    seg = DiscSegment(
        franchise_id="f1",
        franchise_name="Country Bumpkin",
        season_id="s2",
        season_folder_name="Country Bumpkin Season 2",
        season_relative_dir="Anime_1/Country Bumpkin",
        season_container_dir="/media/anime/Anime_1/Country Bumpkin",
        season_mtime="2026-10-13 00:24:05",
        season_number=2,
        kind="season",
        episodes=eps,
        segment_size_bytes=1_000_000_000,
        ep_start=1.0,
        ep_end=2.0,
    )
    disc = PlannedDisc(
        disc_index=1,
        media_type="DVD",
        usable_capacity_bytes=4_620_000_000,
        used_bytes=1_000_000_000,
        remaining_bytes=3_620_000_000,
        fill_percent=21.6,
        segments=[seg],
        distinct_franchises=["f1"],
        suggested_label_text={"f1": "Season 2"},
    )

    raw = generate_dxp_bytes(
        disc=disc,
        container_root="/media/anime",
        windows_root=r"V:\Anime",
        flatten_release_subfolders=True,
        generated_at="2026-12-15 00:17:27",
    )

    # Assert UTF-8 BOM
    assert raw.startswith(b"\xef\xbb\xbf")
    # Assert zero bare \n (all lines use \r\n)
    body = raw[3:]
    assert b"\n" in body
    assert body.replace(b"\r\n", b"").find(b"\n") == -1

    text = raw.decode("utf-8-sig")
    assert '<!DOCTYPE layout PUBLIC "http://www.cdburnerxp.se/help/data.dtd" "">' in text
    assert "<?xml-stylesheet type='text/xsl' href='http://www.cdburnerxp.se/help/compilation.xsl'?>" in text
    assert "<!--data compilation created by CDBurnerXP 4.5.8.7128 (http://cdburnerxp.se)-->" in text

    # Parses cleanly as XML after stripping BOM & prolog
    root = ET.fromstring(text)
    assert root.attrib["version"] == "4.5.8.7128"
    files = root.findall(".//file")
    assert len(files) == 2
    assert files[0].attrib["name"] == "Country Bumpkin & Sword - 01.mkv"
    assert files[0].attrib["path"] == r"V:\Anime\Anime_1\Country Bumpkin\[Erai-raws]\Country Bumpkin & Sword - 01.mkv"
    assert files[1].attrib["name"] == 'Katainaka "Special" - 02.mkv'
    assert "cd\\" not in text.lower()


def test_generate_dxp_translates_multiple_source_roots():
    seg1 = DiscSegment(
        franchise_id="f1",
        franchise_name="Show A",
        season_id="s1",
        season_folder_name="Show A",
        season_relative_dir="Show A",
        season_container_dir="/media/anime/Show A",
        source_container_root="/media/anime",
        source_windows_root=r"L:\Anime\Anime_1",
        season_mtime="2026-10-01 10:00:00",
        season_number=1,
        kind="season",
        episodes=[
            EpisodeItem(
                id="e1",
                filename="Show A - 01.mkv",
                relative_path="Show A/Show A - 01.mkv",
                container_path="/media/anime/Show A/Show A - 01.mkv",
                size_bytes=500_000_000,
                mtime="2026-10-01 10:00:00",
                episode_number=1.0,
                season_number=1,
            )
        ],
        segment_size_bytes=500_000_000,
        ep_start=1.0,
        ep_end=1.0,
    )
    seg2 = DiscSegment(
        franchise_id="f2",
        franchise_name="Show B",
        season_id="s2",
        season_folder_name="Show B",
        season_relative_dir="Show B",
        season_container_dir="/media/anime_2/Show B",
        source_container_root="/media/anime_2",
        source_windows_root=r"D:\MoreAnime",
        season_mtime="2026-10-02 10:00:00",
        season_number=1,
        kind="season",
        episodes=[
            EpisodeItem(
                id="e2",
                filename="Show B - 01.mkv",
                relative_path="Show B/Show B - 01.mkv",
                container_path="/media/anime_2/Show B/Show B - 01.mkv",
                size_bytes=500_000_000,
                mtime="2026-10-02 10:00:00",
                episode_number=1.0,
                season_number=1,
            )
        ],
        segment_size_bytes=500_000_000,
        ep_start=1.0,
        ep_end=1.0,
    )
    disc = PlannedDisc(
        disc_index=1,
        media_type="DVD",
        usable_capacity_bytes=4_620_000_000,
        used_bytes=1_000_000_000,
        remaining_bytes=3_620_000_000,
        fill_percent=21.6,
        segments=[seg1, seg2],
        distinct_franchises=["f1", "f2"],
        suggested_label_text={"f1": None, "f2": None},
    )
    raw = generate_dxp_bytes(disc, container_root="/media/anime", windows_root=r"L:\Anime\Anime_1")
    root = ET.fromstring(raw.decode("utf-8-sig"))
    paths = [el.attrib["path"] for el in root.findall(".//file")]
    assert paths == [
        r"L:\Anime\Anime_1\Show A\Show A - 01.mkv",
        r"D:\MoreAnime\Show B\Show B - 01.mkv",
    ]
