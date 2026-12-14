import io
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.deps import AppContainer
from app.main import create_app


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
