import asyncio
import io
import zipfile
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.deps import AppContainer
from app.main import create_app
from app.models.library import ExternalIds


def _seed_sample_library(anime_root: Path) -> None:
    b1 = anime_root / "Anime_1" / "Dandadan"
    b1.mkdir(parents=True)
    (b1 / "Dandadan - 01.mkv").write_bytes(b"1" * 500_000)
    (b1 / "Dandadan - 02.mkv").write_bytes(b"2" * 500_000)
    (b1 / "cd").mkdir()
    Image.new("RGB", (1000, 1426), (15, 25, 45)).save(b1 / "cd" / "poster.jpg")
    logo = Image.new("RGBA", (800, 310), (0, 0, 0, 0))
    ImageDraw.Draw(logo).rectangle([20, 20, 780, 290], fill=(230, 50, 60, 255))
    logo.save(b1 / "cd" / "logo.png")


def test_full_api_flow_scan_plan_cover_export(tmp_path: Path):
    anime_root = tmp_path / "anime"
    cfg_root = tmp_path / "config"
    exp_root = tmp_path / "exports"
    _seed_sample_library(anime_root)

    container = AppContainer(anime_root=anime_root, config_root=cfg_root, export_root=exp_root)
    app = create_app(container=container)
    client = TestClient(app)

    # 1. Library scan
    r_lib = client.get("/api/library")
    assert r_lib.status_code == 200
    lib = r_lib.json()
    assert lib["total_franchises"] == 1
    season_id = lib["franchises"][0]["seasons"][0]["id"]
    franchise_id = lib["franchises"][0]["id"]

    # 2. Art serving
    r_art = client.get(f"/api/media/art?franchise_id={franchise_id}&kind=logo&thumb=true")
    assert r_art.status_code == 200
    assert r_art.headers["content-type"] == "image/png"

    # 3. Settings update
    r_set = client.put("/api/settings", json={"windows_host_root": r"V:\Anime"})
    assert r_set.status_code == 200
    assert r_set.json()["windows_host_root"] == r"V:\Anime"

    # 4. Plan compute & combo suggestion
    r_combo = client.post("/api/plan/suggest-combos", json={"selected_season_ids": [season_id]})
    assert r_combo.status_code == 200
    assert len(r_combo.json()) >= 1

    r_plan = client.post("/api/plan/compute", json={"selected_season_ids": [season_id], "discs": ["CD"]})
    assert r_plan.status_code == 200
    plan = r_plan.json()
    assert plan["total_allocated_bytes"] == 1_000_000

    # 5. Cover default + logo color extraction
    r_col = client.get(f"/api/covers/colors/{franchise_id}")
    assert r_col.status_code == 200
    assert r_col.json()["fill_rgba"][0] > 180

    r_cov = client.post("/api/covers/default", json={"disc": plan["discs"][0]})
    assert r_cov.status_code == 200
    cover = r_cov.json()
    assert cover["template_id"] == "DL_001"

    # 6. Bundle export (.dxp + .etdx + .zip)
    r_exp = client.post("/api/export/bundle", json={"plan": plan, "covers": [cover], "job_name": "test_batch"})
    assert r_exp.status_code == 200
    exp = r_exp.json()
    assert len(exp["files"]) == 2
    assert exp["bundle_download_url"]

    r_zip = client.get(exp["bundle_download_url"])
    assert r_zip.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r_zip.content)) as zf:
        names = zf.namelist()
        assert any(n.endswith(".dxp") for n in names)
        assert any(n.endswith(".etdx") for n in names)

    # 7. Individual DXP & ETDX export endpoints + custom art upload (never touches anime_root)
    r_dxp = client.post("/api/export/dxp", json={"plan": plan, "job_name": "dxp_only"})
    assert r_dxp.status_code == 200
    assert r_dxp.json()["files"][0]["kind"] == "dxp"

    r_etdx = client.post("/api/export/etdx", json={"plan": plan, "covers": [cover], "job_name": "etdx_only"})
    assert r_etdx.status_code == 200
    assert r_etdx.json()["files"][0]["kind"] == "etdx"

    snap_before = sorted(str(p.relative_to(anime_root)) for p in anime_root.rglob("*"))
    custom_buf = io.BytesIO()
    Image.new("RGB", (1000, 1426), (90, 10, 10)).save(custom_buf, format="JPEG")
    r_up = client.post(
        f"/api/media/art/{franchise_id}",
        data={"kind": "bg"},
        files={"file": ("custom.jpg", custom_buf.getvalue(), "image/jpeg")},
    )
    assert r_up.status_code == 200
    assert r_up.json()["source"] == "custom_upload"
    snap_after = sorted(str(p.relative_to(anime_root)) for p in anime_root.rglob("*"))
    assert snap_before == snap_after

    # 8. Health & Built SPA index.html serving
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json() == {"status": "ok", "app": "CD Writer LX"}

    r_root = client.get("/")
    assert r_root.status_code == 200
    assert "CD Writer LX" in r_root.text

    r_icon = client.get("/icon.png")
    assert r_icon.status_code == 200
    assert r_icon.content.startswith(b"\x89PNG")

    r_fav = client.get("/favicon.svg")
    assert r_fav.status_code == 200
    assert "<svg" in r_fav.text

    # 9. Recommend content for selected discs
    r_rec = client.post(
        "/api/plan/recommend-content",
        json={"discs": ["CD"], "selected_season_ids": [], "allow_partial_franchise_seasons": False},
    )
    assert r_rec.status_code == 200
    recs = r_rec.json()
    assert len(recs) >= 1
    assert season_id in recs[0]["selected_season_ids"]

    # 10. Multi-root settings update & rescan
    anime_root_2 = tmp_path / "anime_2"
    b2 = anime_root_2 / "Frieren"
    b2.mkdir(parents=True)
    (b2 / "Frieren - 01.mkv").write_bytes(b"3" * 400_000)

    r_roots = client.put(
        "/api/settings",
        json={
            "anime_roots": [
                {
                    "id": "root_1",
                    "label": "Drive L",
                    "container_path": str(anime_root),
                    "windows_host_root": r"L:\Anime\Anime_1",
                    "enabled": True,
                },
                {
                    "id": "root_2",
                    "label": "Drive D",
                    "container_path": str(anime_root_2),
                    "windows_host_root": r"D:\MoreAnime",
                    "enabled": True,
                },
            ]
        },
    )
    assert r_roots.status_code == 200
    assert len(r_roots.json()["anime_roots"]) == 2

    r_rescan = client.post("/api/library/scan")
    assert r_rescan.status_code == 200
    assert r_rescan.json()["total_franchises"] == 2

    # 11. Render 120x120mm Print PNG
    r_png = client.post("/api/covers/render-png", json=cover)
    assert r_png.status_code == 200
    assert r_png.headers["content-type"] == "image/png"
    assert r_png.content.startswith(b"\x89PNG")


def test_export_to_cd_writes_into_first_anime_lowest_season_additively(tmp_path: Path):
    anime_root = tmp_path / "anime"
    cfg_root = tmp_path / "config"
    exp_root = tmp_path / "exports"

    s1 = anime_root / "Dandadan"
    s1.mkdir(parents=True)
    (s1 / "Dandadan - 01.mkv").write_bytes(b"1" * 100_000)

    s2 = anime_root / "Dandadan Season 2"
    s2.mkdir(parents=True)
    (s2 / "Dandadan S2 - 01.mkv").write_bytes(b"2" * 200_000)

    fr2 = anime_root / "Frieren"
    fr2.mkdir(parents=True)
    (fr2 / "Frieren - 01.mkv").write_bytes(b"3" * 200_000)

    container = AppContainer(anime_root=anime_root, config_root=cfg_root, export_root=exp_root)
    client = TestClient(create_app(container=container))

    lib = client.get("/api/library").json()
    dandadan = next(f for f in lib["franchises"] if f["primary_title"] == "Dandadan")
    frieren = next(f for f in lib["franchises"] if f["primary_title"] == "Frieren")
    dandadan_s2_id = next(s["id"] for s in dandadan["seasons"] if s["season_number"] == 2)
    frieren_s1_id = frieren["seasons"][0]["id"]

    plan = client.post(
        "/api/plan/compute",
        json={"selected_season_ids": [dandadan_s2_id, frieren_s1_id], "discs": ["DVD"]},
    ).json()
    cover = client.post("/api/covers/default", json={"disc": plan["discs"][0]}).json()

    # Exporting with save_to_cd_folder=True must land in first anime's lowest season cd/ (Dandadan S1)
    r_exp1 = client.post(
        "/api/export/bundle",
        json={"plan": plan, "covers": [cover], "job_name": "mix_disc", "save_to_cd_folder": True},
    )
    assert r_exp1.status_code == 200
    body1 = r_exp1.json()
    assert body1["warnings"] == []
    assert len(body1["cd_written_paths"]) == 2
    cd_dir = s1 / "cd"
    assert cd_dir.is_dir()
    first_dxp = next(Path(p) for p in body1["cd_written_paths"] if p.endswith(".dxp"))
    assert first_dxp.parent == cd_dir
    original_dxp_bytes = first_dxp.read_bytes()

    # Second export must never overwrite existing files in cd/
    r_exp2 = client.post(
        "/api/export/bundle",
        json={"plan": plan, "covers": [cover], "job_name": "mix_disc", "save_to_cd_folder": True},
    )
    assert r_exp2.status_code == 200
    body2 = r_exp2.json()
    assert len(body2["cd_written_paths"]) == 2
    assert set(body2["cd_written_paths"]).isdisjoint(set(body1["cd_written_paths"]))
    assert first_dxp.read_bytes() == original_dxp_bytes

    # Print PNG export to cd/ also writes additively into Dandadan/cd/
    r_png1 = client.post("/api/covers/save-png-to-cd", json={"cover": cover, "plan_id": plan["plan_id"]})
    assert r_png1.status_code == 200
    png_body1 = r_png1.json()
    assert png_body1["warning"] is None
    png1_path = Path(png_body1["saved_path"])
    assert png1_path.parent == cd_dir
    assert png1_path.read_bytes().startswith(b"\x89PNG")

    r_png2 = client.post("/api/covers/save-png-to-cd", json={"cover": cover, "plan_id": plan["plan_id"]})
    assert r_png2.status_code == 200
    png2_path = Path(r_png2.json()["saved_path"])
    assert png2_path != png1_path
    assert png1_path.exists() and png2_path.exists()


def test_bd_asset_and_per_disc_reset_and_uncensored_cover(tmp_path: Path):
    anime_root = tmp_path / "anime"
    cfg_root = tmp_path / "config"
    exp_root = tmp_path / "exports"

    u_dir = anime_root / "Test Show U"
    u_dir.mkdir(parents=True)
    (u_dir / "Test Show - 01.mkv").write_bytes(b"u" * 100_000)

    container = AppContainer(anime_root=anime_root, config_root=cfg_root, export_root=exp_root)
    client = TestClient(create_app(container=container))

    # BD badge asset endpoint
    r_bd = client.get("/api/covers/assets/bd-badge")
    assert r_bd.status_code == 200
    assert r_bd.headers["content-type"] == "image/png"
    assert r_bd.content.startswith(b"\x89PNG")

    lib = client.get("/api/library").json()
    fr = lib["franchises"][0]
    assert fr["is_uncensored"] is True
    sid = fr["seasons"][0]["id"]

    plan = client.post(
        "/api/plan/compute",
        json={"selected_season_ids": [sid], "discs": ["BD"]},
    ).json()
    assert plan["discs"][0]["has_uncensored"] is True

    default_cov = client.post(
        "/api/covers/default",
        json={"disc": plan["discs"][0], "plan_id": plan["plan_id"]},
    ).json()
    assert any(p["slot_id"] == "bd_badge" for p in default_cov["photos"])
    assert any(m["layer_id"] == "uncensored_u" for m in default_cov["messages"])

    # Modify & save override, then reset per disc back to defaults
    modified = dict(default_cov)
    modified["messages"] = [m for m in default_cov["messages"] if m["layer_id"] != "uncensored_u"]
    r_put = client.put(f"/api/covers/{plan['plan_id']}/1", json=modified)
    assert r_put.status_code == 200

    saved_cov = client.post(
        "/api/covers/default",
        json={"disc": plan["discs"][0], "plan_id": plan["plan_id"]},
    ).json()
    assert not any(m["layer_id"] == "uncensored_u" for m in saved_cov["messages"])

    reset_cov = client.post(
        "/api/covers/default",
        json={"disc": plan["discs"][0], "plan_id": plan["plan_id"], "reset": True},
    ).json()
    assert any(m["layer_id"] == "uncensored_u" for m in reset_cov["messages"])

    r_del = client.delete(f"/api/covers/{plan['plan_id']}/1")
    assert r_del.status_code == 200
    assert r_del.json()["reset"] is True

    # Background artwork select-job endpoint returns BulkFetchStatus immediately
    r_sel = client.post(
        f"/api/artwork/select-job/{fr['id']}",
        json={"poster_url": "https://127.0.0.1:9/p.jpg", "provider": "tmdb"},
    )
    assert r_sel.status_code == 200
    sel_job = r_sel.json()
    assert sel_job["job_kind"] == "select"
    assert sel_job["job_id"].startswith("artjob_")


def test_artwork_job_cancel_and_settings_stats(tmp_path: Path):
    anime_root = tmp_path / "anime"
    cfg_root = tmp_path / "config"
    exp_root = tmp_path / "exports"

    s1 = anime_root / "Show Alpha U"
    s1.mkdir(parents=True)
    (s1 / "Show Alpha - 01.mkv").write_bytes(b"a" * 200_000)
    (s1 / "cd").mkdir()
    Image.new("RGB", (600, 900), (20, 40, 80)).save(s1 / "cd" / "poster.jpg")
    Image.new("RGBA", (400, 150), (200, 30, 30, 255)).save(s1 / "cd" / "logo.png")

    s2 = anime_root / "Show Beta"
    s2.mkdir(parents=True)
    (s2 / "Show Beta - 01.mkv").write_bytes(b"b" * 300_000)

    container = AppContainer(anime_root=anime_root, config_root=cfg_root, export_root=exp_root)
    client = TestClient(create_app(container=container))

    lib = client.get("/api/library").json()
    assert lib["total_franchises"] == 2
    fr_beta = next(f for f in lib["franchises"] if "Beta" in f["primary_title"])

    # Seed artwork cache, custom art, Fribb cache, external IDs, cover config, and export
    art_dir = cfg_root / "artwork" / fr_beta["id"]
    art_dir.mkdir(parents=True)
    Image.new("RGB", (800, 1200), (10, 20, 30)).save(art_dir / "poster.jpg")
    Image.new("RGBA", (500, 200), (10, 200, 30, 255)).save(art_dir / "logo.png")
    (art_dir / "meta.json").write_text('{"provider": "fanart"}', encoding="utf-8")

    custom_dir = cfg_root / "custom_art" / fr_beta["id"]
    custom_dir.mkdir(parents=True)
    Image.new("RGB", (500, 700), (5, 5, 5)).save(custom_dir / "custom.jpg")

    cache_dir = cfg_root / "cache"
    cache_dir.mkdir(parents=True)
    (cache_dir / "anime-list-full.json").write_text("[]", encoding="utf-8")

    container.store.save_external_ids(fr_beta["id"], ExternalIds(anilist_id=12345))

    plan = client.post(
        "/api/plan/compute",
        json={"selected_season_ids": [fr_beta["seasons"][0]["id"]], "discs": ["CD"]},
    ).json()
    cov = client.post(
        "/api/covers/default",
        json={"disc": plan["discs"][0], "plan_id": plan["plan_id"]},
    ).json()
    client.put(f"/api/covers/{plan['plan_id']}/1", json=cov)
    client.post("/api/export/dxp", json={"plan": plan, "job_name": "stats_batch"})

    # Job cancel endpoint (404 for unknown, 200 cancelled for known running job)
    assert client.post("/api/artwork/jobs/unknown_job/cancel").status_code == 404

    class _SlowTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            await asyncio.sleep(5.0)
            return httpx.Response(500)

    container.fetcher._injected_client = httpx.AsyncClient(transport=_SlowTransport())
    r_sel = client.post(
        f"/api/artwork/select-job/{fr_beta['id']}",
        json={"poster_url": "https://example.invalid/slow.jpg", "provider": "tmdb"},
    )
    assert r_sel.status_code == 200
    job_id = r_sel.json()["job_id"]
    r_cancel = client.post(f"/api/artwork/jobs/{job_id}/cancel")
    assert r_cancel.status_code == 200
    assert r_cancel.json()["status"] == "cancelled"
    assert r_cancel.json()["active_franchise_ids"] == []

    # Verify stats endpoint reports accurate counts and never touches anime_root
    snap_before = sorted(str(p.relative_to(anime_root)) for p in anime_root.rglob("*"))
    r_stats = client.get("/api/settings/stats")
    assert r_stats.status_code == 200
    stats = r_stats.json()
    snap_after = sorted(str(p.relative_to(anime_root)) for p in anime_root.rglob("*"))
    assert snap_before == snap_after

    assert stats["cached_posters_count"] == 1
    assert stats["cached_posters_bytes"] > 0
    assert stats["cached_logos_count"] == 1
    assert stats["cached_logos_bytes"] > 0
    assert stats["cached_meta_count"] == 1
    assert stats["custom_art_files_count"] == 1
    assert stats["custom_art_bytes"] > 0
    assert stats["fribb_cache_present"] is True
    assert stats["fribb_cache_bytes"] == 2
    assert stats["db_size_bytes"] > 0
    assert stats["exports_job_count"] >= 1
    assert stats["exports_total_bytes"] > 0
    assert stats["total_franchises"] == 2
    assert stats["uncensored_franchises_count"] == 1
    assert stats["external_ids_mapped_count"] == 1
    assert stats["saved_cover_overrides_count"] == 1
    assert len(stats["roots"]) == 1
    assert stats["roots"][0]["exists"] is True
    assert stats["roots"][0]["writable"] is True

    # Clear cached artwork (/config/artwork only first) and confirm local cd/ and custom_art stay untouched
    r_clr = client.post("/api/settings/cache/clear", json={"include_custom_art": False})
    assert r_clr.status_code == 200
    clr = r_clr.json()
    assert clr["removed_files"] == 3
    assert clr["freed_bytes"] > 0
    assert clr["stats"]["cached_posters_count"] == 0
    assert clr["stats"]["cached_logos_count"] == 0
    assert clr["stats"]["artwork_cache_total_bytes"] == 0
    assert clr["stats"]["custom_art_files_count"] == 1
    assert clr["stats"]["fribb_cache_present"] is True

    # Local cd/ inside anime_root was never deleted and Show Alpha keeps full local art while Show Beta has none
    assert (s1 / "cd" / "poster.jpg").is_file()
    assert (s1 / "cd" / "logo.png").is_file()
    snap_after_clear = sorted(str(p.relative_to(anime_root)) for p in anime_root.rglob("*"))
    assert snap_before == snap_after_clear

    lib_after = client.get("/api/library").json()
    alpha_after = next(f for f in lib_after["franchises"] if "Alpha" in f["primary_title"])
    beta_after = next(f for f in lib_after["franchises"] if "Beta" in f["primary_title"])
    assert alpha_after["has_poster"] is True and alpha_after["has_logo"] is True
    # Beta retains custom_art poster until include_custom_art=True, while cached logo is gone
    assert beta_after["has_poster"] is True and beta_after["has_logo"] is False

    # Optional include_custom_art clears custom_art too
    r_clr2 = client.post("/api/settings/cache/clear", json={"include_custom_art": True})
    assert r_clr2.status_code == 200
    assert r_clr2.json()["removed_files"] == 1
    assert r_clr2.json()["stats"]["custom_art_files_count"] == 0
    lib_after2 = client.get("/api/library").json()
    beta_after2 = next(f for f in lib_after2["franchises"] if "Beta" in f["primary_title"])
    assert beta_after2["has_poster"] is False and beta_after2["has_logo"] is False


def test_export_and_save_png_copy_poster_and_logo_to_cd_plus_sd_asset(tmp_path: Path):
    anime_root = tmp_path / "anime"
    cfg_root = tmp_path / "config"
    exp_root = tmp_path / "exports"

    s1 = anime_root / "Test Show"
    s1.mkdir(parents=True)
    (s1 / "Test Show - 01.mkv").write_bytes(b"t" * 200_000)

    e1 = anime_root / "Export Show"
    e1.mkdir(parents=True)
    (e1 / "Export Show - 01.mkv").write_bytes(b"e" * 200_000)

    container = AppContainer(anime_root=anime_root, config_root=cfg_root, export_root=exp_root)
    client = TestClient(create_app(container=container))

    # SD badge asset endpoint serves sd-icon.png
    r_sd = client.get("/api/covers/assets/sd-badge")
    assert r_sd.status_code == 200
    assert r_sd.headers["content-type"] == "image/png"
    assert r_sd.content.startswith(b"\x89PNG")

    lib = client.get("/api/library").json()
    fr_test = next(f for f in lib["franchises"] if f["primary_title"] == "Test Show")
    fr_exp = next(f for f in lib["franchises"] if f["primary_title"] == "Export Show")

    # Seed fetched artwork inside /config/artwork for both franchises (not in cd/ yet)
    for fr in (fr_test, fr_exp):
        art_dir = cfg_root / "artwork" / fr["id"]
        art_dir.mkdir(parents=True)
        Image.new("RGB", (1000, 1426), (40, 80, 120)).save(art_dir / "poster.jpg")
        Image.new("RGBA", (800, 310), (200, 80, 40, 255)).save(art_dir / "logo.png")
        (art_dir / "meta.json").write_text('{"provider": "fanart"}', encoding="utf-8")

    lib = client.post("/api/library/scan").json()
    fr_test = next(f for f in lib["franchises"] if f["primary_title"] == "Test Show")
    fr_exp = next(f for f in lib["franchises"] if f["primary_title"] == "Export Show")

    # 1) Save PNG to cd/ must also save Test Show.jpg + Test Show.png into Test Show/cd/
    plan_test = client.post(
        "/api/plan/compute",
        json={"selected_season_ids": [fr_test["seasons"][0]["id"]], "discs": ["DVD"]},
    ).json()
    cov_test = client.post("/api/covers/default", json={"disc": plan_test["discs"][0]}).json()

    r_png = client.post("/api/covers/save-png-to-cd", json={"cover": cov_test, "plan_id": plan_test["plan_id"]})
    assert r_png.status_code == 200
    png_body = r_png.json()
    assert png_body["warning"] is None
    assert (s1 / "cd" / "Test Show_disc1_120mm.png").is_file()
    assert (s1 / "cd" / "Test Show.jpg").is_file()
    assert (s1 / "cd" / "Test Show.png").is_file()
    assert len(png_body["extra_saved_paths"]) == 2

    # Second Save PNG to cd/ adds a new _120mm_1.png without creating duplicate Test Show_1.jpg/.png
    r_png2 = client.post("/api/covers/save-png-to-cd", json={"cover": cov_test, "plan_id": plan_test["plan_id"]})
    assert r_png2.status_code == 200
    assert r_png2.json()["extra_saved_paths"] == []
    assert not (s1 / "cd" / "Test Show_1.jpg").exists()

    # 2) Exporting with save_to_cd_folder=True saves Export Show.jpg + Export Show.png alongside .dxp/.etdx
    plan_exp = client.post(
        "/api/plan/compute",
        json={"selected_season_ids": [fr_exp["seasons"][0]["id"]], "discs": ["DVD"]},
    ).json()
    cov_exp = client.post("/api/covers/default", json={"disc": plan_exp["discs"][0]}).json()
    r_exp = client.post(
        "/api/export/bundle",
        json={"plan": plan_exp, "covers": [cov_exp], "job_name": "with_art", "save_to_cd_folder": True},
    )
    assert r_exp.status_code == 200
    exp_body = r_exp.json()
    assert exp_body["warnings"] == []
    assert (e1 / "cd" / "Export Show.jpg").is_file()
    assert (e1 / "cd" / "Export Show.png").is_file()
    assert any(p.endswith("Export Show.jpg") for p in exp_body["cd_written_paths"])
    assert any(p.endswith("Export Show.png") for p in exp_body["cd_written_paths"])

    # Also verify /api/export/dxp writes artwork to cd/ when artwork wasn't already in cd/
    e2 = anime_root / "DXP Art Show"
    e2.mkdir(parents=True)
    (e2 / "DXP Art Show - 01.mkv").write_bytes(b"d" * 200_000)
    lib2 = client.post("/api/library/scan").json()
    fr_e2 = next(f for f in lib2["franchises"] if f["primary_title"] == "DXP Art Show")
    art_e2 = cfg_root / "artwork" / fr_e2["id"]
    art_e2.mkdir(parents=True)
    Image.new("RGB", (1000, 1426), (90, 60, 30)).save(art_e2 / "poster.jpg")
    Image.new("RGBA", (800, 310), (40, 200, 100, 255)).save(art_e2 / "logo.png")
    client.post("/api/library/scan")
    plan_e2 = client.post(
        "/api/plan/compute",
        json={"selected_season_ids": [fr_e2["seasons"][0]["id"]], "discs": ["CD"]},
    ).json()
    r_dxp = client.post(
        "/api/export/dxp",
        json={"plan": plan_e2, "job_name": "dxp_art", "save_to_cd_folder": True},
    )
    assert r_dxp.status_code == 200
    assert (e2 / "cd" / "DXP Art Show.jpg").is_file()
    assert (e2 / "cd" / "DXP Art Show.png").is_file()


def test_recommend_pagination_diversity_and_excluded_episodes_api(tmp_path: Path):
    anime_root = tmp_path / "anime"
    cfg_root = tmp_path / "config"
    exp_root = tmp_path / "exports"

    # Dominant 400 KB show + 6 partner 500-550 KB shows against a 1_000_000 B CD capacity
    dom = anime_root / "Dominant Show"
    dom.mkdir(parents=True)
    (dom / "Dominant Show - 01.mkv").write_bytes(b"d" * 200_000)
    (dom / "Dominant Show - 02.mkv").write_bytes(b"d" * 200_000)

    for i in range(6):
        p = anime_root / f"Partner {i}"
        p.mkdir(parents=True)
        (p / f"Partner {i} - 01.mkv").write_bytes(b"p" * (280_000 - i * 5_000))
        (p / f"Partner {i} - 02.mkv").write_bytes(b"p" * (280_000 - i * 5_000))

    container = AppContainer(anime_root=anime_root, config_root=cfg_root, export_root=exp_root)
    client = TestClient(create_app(container=container))

    r_set = client.put(
        "/api/settings",
        json={"media_capacities": {"CD": 1_000_000, "DVD": 4_620_000_000, "BD": 24_200_000_000}},
    )
    assert r_set.status_code == 200

    # Page 1 + Page 2 pagination via offset/limit
    r_p1 = client.post(
        "/api/plan/recommend-content",
        json={"discs": ["CD"], "selected_season_ids": [], "offset": 0, "limit": 5},
    )
    assert r_p1.status_code == 200
    p1_raw = r_p1.json()
    assert len(p1_raw) == 5  # 4 items + 1 peek confirms hasMore

    r_p2 = client.post(
        "/api/plan/recommend-content",
        json={"discs": ["CD"], "selected_season_ids": [], "offset": 4, "limit": 5},
    )
    assert r_p2.status_code == 200
    p2_raw = r_p2.json()
    assert len(p2_raw) >= 1

    combined = [*p1_raw[:4], *p2_raw[:4]]
    counts: dict[str, int] = {}
    seen_ids: set[str] = set()
    for rec in combined:
        assert rec["id"] not in seen_ids
        seen_ids.add(rec["id"])
        for name in rec["franchise_names"]:
            counts[name] = counts.get(name, 0) + 1
            assert counts[name] <= 2

    # Compute plan & exclude 1 episode on /api/plan/compute + /api/plan/suggest-combos
    lib = client.get("/api/library").json()
    dom_fr = next(f for f in lib["franchises"] if f["primary_title"] == "Dominant Show")
    dom_sid = dom_fr["seasons"][0]["id"]
    ep2_id = dom_fr["seasons"][0]["episodes"][1]["id"]

    r_plan = client.post(
        "/api/plan/compute",
        json={"selected_season_ids": [dom_sid], "discs": ["CD"], "excluded_episode_ids": [ep2_id]},
    )
    assert r_plan.status_code == 200
    plan = r_plan.json()
    assert plan["total_allocated_bytes"] == 200_000
    assert plan["discs"][0]["segments"][0]["is_partial_season"] is True
    assert len(plan["discs"][0]["segments"][0]["episodes"]) == 1

    r_combos = client.post(
        "/api/plan/suggest-combos",
        json={"selected_season_ids": [dom_sid], "excluded_episode_ids": [ep2_id]},
    )
    assert r_combos.status_code == 200
    assert r_combos.json()[0]["waste_bytes"] == 800_000


def test_default_print_preset_persists_across_app_restart(tmp_path: Path):
    anime_root = tmp_path / "anime"
    cfg_root = tmp_path / "config"
    exp_root = tmp_path / "exports"
    _seed_sample_library(anime_root)

    # First session: switch default print preset to Sticker Label (20 / 118 mm)
    c1 = AppContainer(anime_root=anime_root, config_root=cfg_root, export_root=exp_root)
    client1 = TestClient(create_app(container=c1))
    lib = client1.get("/api/library").json()
    sid = lib["franchises"][0]["seasons"][0]["id"]
    plan1 = client1.post("/api/plan/compute", json={"selected_season_ids": [sid], "discs": ["DVD"]}).json()

    cov_before = client1.post("/api/covers/default", json={"disc": plan1["discs"][0]}).json()
    assert cov_before["print_preset_id"] == "hp_dvd"
    assert cov_before["inner_diameter_mm"] == 23.0

    r_put = client1.put("/api/settings", json={"default_print_preset_id": "sticker_label"})
    assert r_put.status_code == 200
    assert r_put.json()["default_print_preset_id"] == "sticker_label"

    # Simulated restart: brand new AppContainer pointing at same config_root
    c2 = AppContainer(anime_root=anime_root, config_root=cfg_root, export_root=exp_root)
    client2 = TestClient(create_app(container=c2))
    assert client2.get("/api/settings").json()["default_print_preset_id"] == "sticker_label"
    plan2 = client2.post("/api/plan/compute", json={"selected_season_ids": [sid], "discs": ["DVD"]}).json()
    cov_after = client2.post("/api/covers/default", json={"disc": plan2["discs"][0]}).json()
    assert cov_after["print_preset_id"] == "sticker_label"
    assert cov_after["inner_diameter_mm"] == 20.0
    assert cov_after["outer_diameter_mm"] == 118.0

    # Clearing back to null restores per-disc-type default
    r_clr = client2.put("/api/settings", json={"default_print_preset_id": None})
    assert r_clr.status_code == 200
    assert r_clr.json()["default_print_preset_id"] is None
    cov_reset = client2.post("/api/covers/default", json={"disc": plan2["discs"][0]}).json()
    assert cov_reset["print_preset_id"] == "hp_dvd"


def test_long_path_detection_and_confirmation_episode_rename_flow(tmp_path: Path):
    anime_root = tmp_path / "anime"
    cfg_root = tmp_path / "config"
    exp_root = tmp_path / "exports"

    long_folder = (
        "I Became a Legend After My 10 Year-Long Last Stand "
        "(Koko wa Ore ni Makasete Saki ni Ike to Itte kara 10-nen ga Tattara Densetsu ni Natteita)"
    )
    show_dir = anime_root / long_folder
    show_dir.mkdir(parents=True)

    short_ep = show_dir / "Kokoore - 01.mkv"
    long_ep7 = show_dir / (
        "I.Became.a.Legend.after.My.10.Year-Long.Last.Stand.S01E07.1080p.CR.WEB-DL.JPN.AAC2.0.H.264.MSubs-ToonsHub.mkv"
    )
    long_ep10 = show_dir / (
        "I.Became.a.Legend.after.My.10.Year-Long.Last.Stand.S01E10.1080p.CR.WEB-DL.JPN.AAC2.0.H.264.MSubs-ToonsHub.mkv"
    )
    short_ep.write_bytes(b"1" * 100_000)
    long_ep7.write_bytes(b"7" * 100_000)
    long_ep10.write_bytes(b"0" * 100_000)

    container = AppContainer(anime_root=anime_root, config_root=cfg_root, export_root=exp_root)
    client = TestClient(create_app(container=container))
    client.put("/api/settings", json={"windows_host_root": r"L:\Anime\Anime_1"})

    lib = client.get("/api/library").json()
    sid = lib["franchises"][0]["seasons"][0]["id"]
    plan = client.post("/api/plan/compute", json={"selected_season_ids": [sid], "discs": ["DVD"]}).json()

    issues = plan["long_path_issues"]
    assert len(issues) == 2
    assert all(item["current_path_length"] > 259 for item in issues)
    assert all(item["can_auto_shorten"] is True for item in issues)
    assert all(item["proposed_path_length"] <= 259 for item in issues)
    proposed_names = {item["current_filename"]: item["proposed_filename"] for item in issues}
    assert "S01E07" in proposed_names[long_ep7.name]
    assert "S01E10" in proposed_names[long_ep10.name]
    assert len(proposed_names[long_ep7.name]) <= 60
    assert any("LONG_PATH" in w for w in plan["warnings"])

    # Reject unsafe/collision renames
    bad_res = client.post(
        "/api/library/rename-episodes",
        json={"items": [{"episode_id": issues[0]["episode_id"], "new_filename": "../escape.mkv"}]},
    )
    assert bad_res.status_code == 200
    assert bad_res.json()["renamed_count"] == 0
    assert len(bad_res.json()["errors"]) == 1

    coll_res = client.post(
        "/api/library/rename-episodes",
        json={"items": [{"episode_id": issues[0]["episode_id"], "new_filename": short_ep.name}]},
    )
    assert coll_res.status_code == 200
    assert coll_res.json()["renamed_count"] == 0
    assert "already exists" in coll_res.json()["errors"][0].lower()

    # Confirm valid renames
    ok_res = client.post(
        "/api/library/rename-episodes",
        json={
            "items": [
                {"episode_id": item["episode_id"], "new_filename": item["proposed_filename"]}
                for item in issues
            ]
        },
    )
    assert ok_res.status_code == 200
    body = ok_res.json()
    assert body["renamed_count"] == 2
    assert body["errors"] == []
    assert not long_ep7.exists()
    assert not long_ep10.exists()
    assert (show_dir / proposed_names[long_ep7.name]).is_file()
    assert (show_dir / proposed_names[long_ep10.name]).is_file()

    # Episode numbers must still parse accurately on rescan & clear long_path_issues
    ep_nums = [ep["episode_number"] for ep in body["library"]["franchises"][0]["seasons"][0]["episodes"]]
    assert ep_nums == [1.0, 7.0, 10.0]

    plan_after = client.post("/api/plan/compute", json={"selected_season_ids": [sid], "discs": ["DVD"]}).json()
    assert plan_after["long_path_issues"] == []
    assert not any("LONG_PATH" in w for w in plan_after["warnings"])

    dxp_res = client.post("/api/export/dxp", json={"plan": plan_after, "job_name": "short_paths"})
    assert dxp_res.status_code == 200
    dxp_file = exp_root / dxp_res.json()["job_id"] / dxp_res.json()["files"][0]["filename"]
    dxp_text = dxp_file.read_text(encoding="utf-8-sig")
    assert proposed_names[long_ep7.name] in dxp_text
    assert proposed_names[long_ep10.name] in dxp_text


def test_export_writes_all_saved_posters_and_logos_to_cd_and_deduplicates(tmp_path: Path):
    import hashlib

    anime_root = tmp_path / "anime"
    cfg_root = tmp_path / "config"
    exp_root = tmp_path / "exports"
    show_dir = anime_root / "Anime_1" / "Multi Art Show"
    show_dir.mkdir(parents=True)
    ep = show_dir / "Multi Art Show - 01.mkv"
    ep.write_bytes(b"v" * (20 * 1024 * 1024))

    container = AppContainer(
        config_root=cfg_root,
        anime_root=anime_root,
        export_root=exp_root,
    )
    client = TestClient(create_app(container=container))

    lib = client.get("/api/library").json()
    fr = lib["franchises"][0]
    art_dir = cfg_root / "artwork" / fr["id"]
    art_dir.mkdir(parents=True)
    poster1 = art_dir / "poster.jpg"
    poster2 = art_dir / "poster_2.jpg"
    logo1 = art_dir / "logo.png"
    logo2 = art_dir / "logo_2.png"
    Image.new("RGB", (1000, 1426), (30, 60, 120)).save(poster1, format="JPEG", quality=95)
    Image.new("RGB", (1200, 1800), (190, 60, 80)).save(poster2, format="JPEG", quality=95)
    Image.new("RGBA", (800, 310), (220, 220, 50, 255)).save(logo1, format="PNG")
    Image.new("RGBA", (900, 340), (60, 210, 190, 255)).save(logo2, format="PNG")

    lib = client.post("/api/library/scan").json()
    sid = lib["franchises"][0]["seasons"][0]["id"]
    plan = client.post("/api/plan/compute", json={"selected_season_ids": [sid], "discs": ["DVD"]}).json()
    cov = client.post("/api/covers/default", json={"disc": plan["discs"][0]}).json()

    # Switch active cover background to poster_2
    cov["photos"][0]["image_path"] = str(poster2)
    cov["photos"][0]["filename"] = "poster_2.jpg"

    res1 = client.post(
        "/api/export/bundle",
        json={"plan": plan, "covers": [cov], "job_name": "multi_variants", "save_to_cd_folder": True},
    )
    assert res1.status_code == 200
    body1 = res1.json()
    cd_dir = show_dir / "cd"
    written_names = {Path(p).name for p in body1["cd_written_paths"]}
    assert {"Multi Art Show.jpg", "Multi Art Show_1.jpg", "Multi Art Show.png", "Multi Art Show_1.png"}.issubset(
        written_names
    )
    # Active 2nd poster gets primary Multi Art Show.jpg, 1st poster gets Multi Art Show_1.jpg
    assert hashlib.sha256((cd_dir / "Multi Art Show.jpg").read_bytes()).hexdigest() == hashlib.sha256(
        poster2.read_bytes()
    ).hexdigest()
    assert hashlib.sha256((cd_dir / "Multi Art Show_1.jpg").read_bytes()).hexdigest() == hashlib.sha256(
        poster1.read_bytes()
    ).hexdigest()

    # Re-exporting must deduplicate identical content hashes without adding _2 copies
    res2 = client.post(
        "/api/export/bundle",
        json={"plan": plan, "covers": [cov], "job_name": "multi_variants_2", "save_to_cd_folder": True},
    )
    assert res2.status_code == 200
    written_art_2 = [
        p
        for p in res2.json()["cd_written_paths"]
        if Path(p).suffix.lower() in {".jpg", ".png"}
    ]
    assert written_art_2 == []
    assert not (cd_dir / "Multi Art Show_2.jpg").exists()
    assert not (cd_dir / "Multi Art Show_2.png").exists()
