import asyncio
import io
import json
import threading
import time
from pathlib import Path

import httpx
from PIL import Image

from app.db.store import AppSettings, AppStore
from app.models.library import AnimeFranchise, LibraryIndex, SeasonEntry
from app.services.artwork_fetcher import ArtworkFetcher


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (800, 310), (255, 0, 0, 255)).save(buf, format="PNG")
    return buf.getvalue()


def _jpg_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (1000, 1426), (10, 20, 40)).save(buf, format="JPEG")
    return buf.getvalue()


def _make_franchise(fid: str = "fr_dandadan", title: str = "Dandadan", season_dir: str = "") -> AnimeFranchise:
    return AnimeFranchise(
        id=fid,
        primary_title=title,
        alternate_title=None,
        display_name=title,
        seasons=[
            SeasonEntry(
                id="sn_1",
                franchise_id=fid,
                bucket="Anime_1",
                folder_name=title,
                relative_dir=f"Anime_1/{title}",
                container_dir=season_dir or f"/media/anime/Anime_1/{title}",
                primary_title=title,
                season_number=1,
                kind="season",
            )
        ],
    )


def test_artwork_fetcher_zero_key_uses_anilist_fallback(tmp_path: Path):
    cfg = tmp_path / "config"
    anime_root = tmp_path / "anime"
    anime_root.mkdir()
    store = AppStore(cfg / "app.db")

    # Pre-seed Fribb offline cache to avoid GitHub network call
    (cfg / "cache").mkdir(parents=True)
    (cfg / "cache" / "anime-list-full.json").write_text(
        json.dumps([{"anilist_id": 171018, "mal_id": 57334, "thetvdb_id": 439972, "themoviedb_id": 240411}]),
        encoding="utf-8",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if "graphql.anilist.co" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "data": {
                        "Page": {
                            "media": [
                                {
                                    "id": 171018,
                                    "idMal": 57334,
                                    "format": "TV",
                                    "title": {"english": "DAN DA DAN", "romaji": "Dandadan", "native": "ダンダダン"},
                                    "synonyms": [],
                                    "coverImage": {"extraLarge": "https://img.example/anilist.jpg"},
                                }
                            ]
                        }
                    }
                },
            )
        return httpx.Response(404)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            fetcher = ArtworkFetcher(store=store, config_root=cfg, anime_root=anime_root, client=client)
            res = await fetcher.get_candidates(_make_franchise(), AppSettings())
            assert res.resolved_ids.anilist_id == 171018
            assert res.resolved_ids.tvdb_id == 439972
            assert res.resolved_ids.tmdb_id == 240411
            assert len(res.posters) == 1
            assert res.posters[0].provider == "anilist"
            assert res.logos == []

    asyncio.run(run())


def test_artwork_fetcher_fanart_tmdb_waterfall_and_additive_cd_write(tmp_path: Path):
    cfg = tmp_path / "config"
    anime_root = tmp_path / "anime"
    season_dir = anime_root / "Anime_1" / "Dandadan"
    season_dir.mkdir(parents=True)
    existing_ep = season_dir / "Dandadan - 01.mkv"
    existing_ep.write_bytes(b"video-data")
    existing_art = season_dir / "cd" / "dandadan.jpg"
    existing_art.parent.mkdir(parents=True)
    existing_art.write_bytes(b"keep-existing")

    store = AppStore(cfg / "app.db")
    (cfg / "cache").mkdir(parents=True)
    (cfg / "cache" / "anime-list-full.json").write_text(
        json.dumps([{"anilist_id": 171018, "mal_id": 57334, "thetvdb_id": 439972, "themoviedb_id": 240411}]),
        encoding="utf-8",
    )

    jpg_data = _jpg_bytes()
    png_data = _png_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "graphql.anilist.co" in url:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "Page": {
                            "media": [
                                {
                                    "id": 171018,
                                    "idMal": 57334,
                                    "format": "TV",
                                    "title": {"english": "Dandadan", "romaji": "Dandadan"},
                                    "synonyms": [],
                                    "coverImage": {"extraLarge": "https://img.example/anilist.jpg"},
                                }
                            ]
                        }
                    }
                },
            )
        if "webservice.fanart.tv/v3/tv/439972" in url:
            return httpx.Response(
                200,
                json={
                    "tvposter": [{"id": "1", "url": "https://img.example/fanart_poster.jpg", "lang": "en", "likes": "5"}],
                    "hdtvlogo": [
                        {"id": "2", "url": "https://img.example/fanart_ja.png", "lang": "ja", "likes": "9"},
                        {"id": "3", "url": "https://img.example/fanart_en.png", "lang": "en", "likes": "3"},
                    ],
                },
            )
        if "api.themoviedb.org/3/tv/240411/images" in url:
            return httpx.Response(
                200,
                json={
                    "posters": [{"file_path": "/tmdb_textless.jpg", "iso_639_1": None, "width": 2000, "height": 3000, "vote_average": 8.0}],
                    "logos": [{"file_path": "/tmdb_logo.png", "iso_639_1": "en", "width": 1600, "height": 600, "vote_average": 9.0}],
                },
            )
        if url in ("https://img.example/fanart_poster.jpg", "https://image.tmdb.org/t/p/original/tmdb_textless.jpg"):
            return httpx.Response(200, content=jpg_data)
        if url == "https://img.example/fanart_en.png":
            return httpx.Response(200, content=png_data)
        return httpx.Response(404)

    settings = AppSettings(
        fanart_tv_api_key="ftv-key",
        tmdb_api_key="tmdb-key",
        save_fetched_art_to_cd_folder=True,
    )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            fetcher = ArtworkFetcher(store=store, config_root=cfg, anime_root=anime_root, client=client)
            fr = _make_franchise(season_dir=str(season_dir))
            cands = await fetcher.get_candidates(fr, settings)
            # Clean title-free/textless poster (TMDB iso_639_1=None) beats titled Fanart poster
            assert cands.posters[0].is_textless is True
            assert [p.provider for p in cands.posters] == ["tmdb", "fanart", "anilist"]
            # English logo ranks ahead of Japanese logo
            assert cands.logos[0].language == "en"
            assert cands.logos[0].url == "https://img.example/fanart_en.png"

            art_info, warnings = await fetcher.download_and_save_artwork(
                fr,
                settings,
                poster_url=cands.posters[0].url,
                logo_url=cands.logos[0].url,
                provider=cands.posters[0].provider,
            )
            assert not warnings
            assert (cfg / "artwork" / fr.id / "poster.jpg").is_file()
            assert (cfg / "artwork" / fr.id / "logo.png").is_file()
            assert art_info.source == "fetched_tmdb"

            # HARD CONDITION CHECK: existing episode and existing cd/dandadan.jpg are untouched!
            assert existing_ep.read_bytes() == b"video-data"
            assert existing_art.read_bytes() == b"keep-existing"
            # New files were added cleanly without overwriting
            assert (season_dir / "cd" / "dandadan_1.jpg").is_file()
            assert (season_dir / "cd" / "dandadan.png").is_file()

    asyncio.run(run())


def test_artwork_fetcher_per_season_and_multiple_variants(tmp_path: Path):
    cfg = tmp_path / "config"
    anime_root = tmp_path / "anime"
    s2_dir = anime_root / "Dandadan Season 2"
    s2_dir.mkdir(parents=True)
    store = AppStore(cfg / "app.db")

    jpg1 = _jpg_bytes()
    jpg2 = _jpg_bytes()
    png1 = _png_bytes()
    png2 = _png_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://img.example/s2_p1.jpg":
            return httpx.Response(200, content=jpg1)
        if url == "https://img.example/s2_p2.jpg":
            return httpx.Response(200, content=jpg2)
        if url == "https://img.example/s2_l1.png":
            return httpx.Response(200, content=png1)
        if url == "https://img.example/s2_l2.png":
            return httpx.Response(200, content=png2)
        return httpx.Response(404)

    fr = AnimeFranchise(
        id="fr_dandadan",
        primary_title="Dandadan",
        display_name="Dandadan",
        seasons=[
            SeasonEntry(
                id="sn_1",
                franchise_id="fr_dandadan",
                bucket="Root",
                folder_name="Dandadan",
                relative_dir="Dandadan",
                container_dir=str(anime_root / "Dandadan"),
                primary_title="Dandadan",
                season_number=1,
                kind="season",
            ),
            SeasonEntry(
                id="sn_2",
                franchise_id="fr_dandadan",
                bucket="Root",
                folder_name="Dandadan Season 2",
                relative_dir="Dandadan Season 2",
                container_dir=str(s2_dir),
                primary_title="Dandadan",
                season_number=2,
                kind="season",
            ),
        ],
    )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            fetcher = ArtworkFetcher(store=store, config_root=cfg, anime_root=anime_root, client=client)
            info, warnings = await fetcher.download_and_save_artwork(
                franchise=fr,
                settings=AppSettings(save_fetched_art_to_cd_folder=True),
                season_id="sn_2",
                poster_urls=["https://img.example/s2_p1.jpg", "https://img.example/s2_p2.jpg"],
                logo_urls=["https://img.example/s2_l1.png", "https://img.example/s2_l2.png"],
                provider="tmdb",
            )
            assert not warnings
            s2_cache = cfg / "artwork" / "fr_dandadan" / "seasons" / "sn_2"
            assert (s2_cache / "poster.jpg").is_file()
            assert (s2_cache / "poster_2.jpg").is_file()
            assert (s2_cache / "logo.png").is_file()
            assert (s2_cache / "logo_2.png").is_file()
            assert len(info.saved_posters) == 2
            assert len(info.saved_logos) == 2
            assert info.scope == "season"
            assert (s2_dir / "cd" / "dandadan-s2.jpg").is_file()
            assert (s2_dir / "cd" / "dandadan-s2_2.jpg").is_file()

    asyncio.run(run())


def test_cross_provider_english_logo_priority_and_background_select_job(tmp_path: Path):
    cfg = tmp_path / "config"
    anime_root = tmp_path / "anime"
    s1_dir = anime_root / "TestAnime"
    s1_dir.mkdir(parents=True)
    store = AppStore(cfg / "app.db")
    (cfg / "cache").mkdir(parents=True)
    (cfg / "cache" / "anime-list-full.json").write_text(
        json.dumps([{"anilist_id": 1001, "mal_id": 2001, "thetvdb_id": 3001, "themoviedb_id": 4001}]),
        encoding="utf-8",
    )

    jpg_data = _jpg_bytes()
    png_data = _png_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "graphql.anilist.co" in url:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "Page": {
                            "media": [
                                {
                                    "id": 1001,
                                    "idMal": 2001,
                                    "format": "TV",
                                    "title": {"english": "TestAnime", "romaji": "TestAnime"},
                                    "synonyms": [],
                                    "coverImage": {"extraLarge": "https://img.example/ani.jpg"},
                                }
                            ]
                        }
                    }
                },
            )
        if "webservice.fanart.tv/v3/tv/3001" in url:
            return httpx.Response(
                200,
                json={
                    "tvposter": [
                        {"id": "10", "url": "https://img.example/fanart_titled.jpg", "lang": "en", "likes": "9"},
                        {"id": "11", "url": "https://img.example/fanart_clean.jpg", "lang": "00", "likes": "1"},
                    ],
                    "hdtvlogo": [{"id": "12", "url": "https://img.example/fanart_ja.png", "lang": "ja", "likes": "9"}],
                },
            )
        if "api.themoviedb.org/3/tv/4001/images" in url:
            return httpx.Response(
                200,
                json={
                    "posters": [],
                    "logos": [{"file_path": "/tmdb_en.png", "iso_639_1": "en", "width": 800, "height": 310, "vote_average": 5.0}],
                },
            )
        if url == "https://img.example/fanart_clean.jpg":
            return httpx.Response(200, content=jpg_data)
        if url == "https://image.tmdb.org/t/p/original/tmdb_en.png":
            return httpx.Response(200, content=png_data)
        return httpx.Response(404)

    settings = AppSettings(fanart_tv_api_key="f-key", tmdb_api_key="t-key")
    fr = _make_franchise(fid="fr_testanime", title="TestAnime", season_dir=str(s1_dir))

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            fetcher = ArtworkFetcher(store=store, config_root=cfg, anime_root=anime_root, client=client)
            cands = await fetcher.get_candidates(fr, settings)
            # Textless lang="00" beats higher-liked lang="en" poster; TMDB English logo beats Fanart Japanese logo
            assert cands.posters[0].url == "https://img.example/fanart_clean.jpg"
            assert cands.logos[0].language == "en"
            assert cands.logos[0].provider == "tmdb"

            refreshed_calls = []
            job = fetcher.start_select_job(
                franchise=fr,
                settings=settings,
                poster_url=cands.posters[0].url,
                logo_url=cands.logos[0].url,
                provider="tmdb",
                on_library_refresh=lambda: refreshed_calls.append(True),
            )
            assert job.job_kind == "select"
            assert job.current_franchise_id == fr.id
            assert job.active_franchise_ids == [fr.id]
            for _ in range(40):
                await asyncio.sleep(0.02)
                if job.status != "running":
                    break
            assert job.status == "completed"
            assert job.completed == 2 and job.total == 2
            assert job.active_franchise_ids == []
            assert refreshed_calls == [True]
            assert (cfg / "artwork" / fr.id / "poster.jpg").is_file()
            assert (cfg / "artwork" / fr.id / "logo.png").is_file()

    asyncio.run(run())


def test_artwork_fetcher_cancel_bulk_and_select_jobs(tmp_path: Path):
    cfg = tmp_path / "config"
    anime_root = tmp_path / "anime"
    anime_root.mkdir()
    store = AppStore(cfg / "app.db")
    (cfg / "cache").mkdir(parents=True)
    (cfg / "cache" / "anime-list-full.json").write_text("[]", encoding="utf-8")

    jpg_data = _jpg_bytes()
    requested_titles: list[str] = []

    class _SlowTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if "graphql.anilist.co" in url:
                body = json.loads(request.content.decode("utf-8"))
                q = body.get("variables", {}).get("search", "")
                requested_titles.append(q)
                await asyncio.sleep(0.08)
                return httpx.Response(
                    200,
                    json={
                        "data": {
                            "Page": {
                                "media": [
                                    {
                                        "id": len(requested_titles) + 500,
                                        "idMal": len(requested_titles) + 600,
                                        "format": "TV",
                                        "title": {"english": q, "romaji": q},
                                        "synonyms": [],
                                        "coverImage": {"extraLarge": f"https://img.example/{len(requested_titles)}.jpg"},
                                    }
                                ]
                            }
                        }
                    },
                )
            if "img.example/" in url:
                await asyncio.sleep(0.08)
                return httpx.Response(200, content=jpg_data)
            return httpx.Response(404)

    franchises = [
        _make_franchise(fid=f"fr_show_{idx}", title=f"Show {idx}", season_dir=str(anime_root / f"Show {idx}"))
        for idx in range(1, 5)
    ]
    lib = LibraryIndex(scanned_at="2026-01-01T00:00:00Z", container_root=str(anime_root), franchises=franchises)

    async def run():
        async with httpx.AsyncClient(transport=_SlowTransport()) as client:
            fetcher = ArtworkFetcher(store=store, config_root=cfg, anime_root=anime_root, client=client)
            job_id = fetcher.start_bulk_fetch(lib, AppSettings())
            await asyncio.sleep(0.22)
            cancelled = fetcher.cancel_job(job_id)
            assert cancelled is not None
            assert cancelled.status == "cancelled"
            await asyncio.sleep(0.08)
            job = fetcher.bulk_jobs[job_id]
            assert job.status == "cancelled"
            assert job.active_franchise_ids == []
            assert job.current_franchise_id is None
            assert job.completed < len(franchises)
            assert len(requested_titles) < len(franchises)

    asyncio.run(run())


def test_candidates_lookup_runs_during_blocked_library_refresh(tmp_path: Path):
    """A picker lookup must finish while a bulk job's library refresh is still blocked."""
    cfg = tmp_path / "config"
    anime_root = tmp_path / "anime"
    anime_root.mkdir()
    store = AppStore(cfg / "app.db")
    fr = _make_franchise(fid="fr_lookup", title="Lookup Show", season_dir=str(anime_root / "Lookup Show"))
    lib = LibraryIndex(
        scanned_at="2026-01-01T00:00:00Z",
        container_root=str(anime_root),
        franchises=[fr],
    )
    refresh_blocking = threading.Event()

    def refresh() -> None:
        refresh_blocking.set()
        time.sleep(0.4)
        refresh_blocking.clear()

    def handler(request: httpx.Request) -> httpx.Response:
        if "graphql.anilist.co" in str(request.url):
            return httpx.Response(200, json={"data": {"Page": {"media": []}}})
        return httpx.Response(404)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            fetcher = ArtworkFetcher(store=store, config_root=cfg, anime_root=anime_root, client=client)
            job_id = fetcher.start_bulk_fetch(lib, AppSettings(), on_library_refresh=refresh)

            async def lookup_while_refresh_blocks() -> bool:
                for _ in range(100):
                    if refresh_blocking.is_set():
                        break
                    await asyncio.sleep(0.01)
                else:
                    raise AssertionError("library refresh never started")
                during_refresh = refresh_blocking.is_set()
                result = await fetcher.get_candidates(fr, AppSettings())
                assert result.franchise_id == fr.id
                return during_refresh

            during = await asyncio.wait_for(lookup_while_refresh_blocks(), timeout=3)
            assert during is True

            job = fetcher.bulk_jobs[job_id]
            for _ in range(40):
                if job.status != "running":
                    break
                await asyncio.sleep(0.05)
            assert job.status == "completed"

    asyncio.run(run())


def test_failed_fribb_fetch_is_retried(tmp_path: Path):
    """An empty Fribb failure must not stick; the next search can resolve TVDB."""
    cfg = tmp_path / "config"
    anime_root = tmp_path / "anime"
    anime_root.mkdir()
    store = AppStore(cfg / "app.db")
    fr = _make_franchise(fid="fr_gokushufudou", title="Gokushufudou")
    fribb_attempts = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "graphql.anilist.co" in url:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "Page": {
                            "media": [
                                {
                                    "id": 125426,
                                    "idMal": 43690,
                                    "format": "TV",
                                    "title": {"english": "Gokushufudou", "romaji": "Gokushufudou"},
                                    "synonyms": [],
                                    "coverImage": {"extraLarge": "https://img.example/ani.jpg"},
                                }
                            ]
                        }
                    }
                },
            )
        if "anime-list-full.json" in url:
            fribb_attempts["n"] += 1
            if fribb_attempts["n"] == 1:
                return httpx.Response(500, json={"error": "unavailable"})
            return httpx.Response(
                200,
                json=[
                    {
                        "anilist_id": 125426,
                        "mal_id": 43690,
                        "thetvdb_id": "391005",
                        "themoviedb_id": "112160",
                    }
                ],
            )
        return httpx.Response(404)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            fetcher = ArtworkFetcher(store=store, config_root=cfg, anime_root=anime_root, client=client)
            first = await fetcher.get_candidates(fr, AppSettings())
            assert first.resolved_ids.anilist_id == 125426
            assert first.resolved_ids.tvdb_id is None
            assert fetcher._fribb_by_anilist is None

            second = await fetcher.get_candidates(fr, AppSettings())
            assert second.resolved_ids.tvdb_id == 391005
            assert second.resolved_ids.tmdb_id == 112160
            assert fribb_attempts["n"] == 2

    asyncio.run(run())


def test_artwork_fetcher_hd_poster_beats_low_res_and_preserves_baseline_jpeg(tmp_path: Path):
    import io
    from PIL import Image
    from app.services.artwork_fetcher import _encode_jpeg

    # 1. Valid baseline RGB JPEG bytes are saved untouched without recompression
    buf = io.BytesIO()
    Image.new("RGB", (64, 96), (95, 130, 175)).save(buf, format="JPEG", quality=91)
    baseline_raw = buf.getvalue()
    out_jpg = tmp_path / "preserved.jpg"
    _encode_jpeg(baseline_raw, out_jpg)
    assert out_jpg.read_bytes() == baseline_raw

    # 2. HD textless TMDB poster outranks <800 px textless TMDB poster even with fewer votes
    cfg = tmp_path / "config"
    anime_root = tmp_path / "anime"
    anime_root.mkdir()
    store = AppStore(cfg / "app.db")
    (cfg / "cache").mkdir(parents=True)
    (cfg / "cache" / "anime-list-full.json").write_text("[]", encoding="utf-8")

    fr = _make_franchise(fid="fr_quality", title="Quality Anime")
    fr.external_ids.tmdb_id = 77777

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.themoviedb.org/3/tv/77777/images" in url:
            return httpx.Response(
                200,
                json={
                    "posters": [
                        {
                            "file_path": "/lowres_smudged.jpg",
                            "iso_639_1": None,
                            "width": 700,
                            "height": 1000,
                            "vote_average": 8.5,
                        },
                        {
                            "file_path": "/hd_crisp.jpg",
                            "iso_639_1": None,
                            "width": 2000,
                            "height": 3000,
                            "vote_average": 2.0,
                        },
                    ],
                    "logos": [],
                },
            )
        return httpx.Response(404)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            fetcher = ArtworkFetcher(store=store, config_root=cfg, anime_root=anime_root, client=client)
            cands = await fetcher.get_candidates(fr, AppSettings(tmdb_api_key="t-key"))
            assert len(cands.posters) == 2
            assert cands.posters[0].url.endswith("/hd_crisp.jpg")
            assert cands.posters[0].width == 2000
            assert cands.posters[1].url.endswith("/lowres_smudged.jpg")
            assert cands.posters[1].width == 700

    asyncio.run(run())
