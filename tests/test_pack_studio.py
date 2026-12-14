import io
import json
from pathlib import Path
import zipfile

from fastapi.testclient import TestClient
import pytest

from app import create_app


@pytest.fixture
def studio_client(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        template = client.get("/api/characters/template.zip")
        assert template.status_code == 200
        imported = client.post(
            "/api/characters/import",
            files={"file": ("template.zip", template.content, "application/zip")},
        )
        assert imported.status_code == 201
        yield client


def test_update_pack(studio_client):
    url = "/api/characters/my_cat"
    response = studio_client.put(url, json={
        "name": "  小橘  ",
        "personality": " 安静 ",
        "accent": "#12ab34",
        "system_prompt": " 陪伴用户 ",
        "mouth": {"x": -10, "y": 200},
        "lines": {"greeting": " 你好呀 ", "chatter": [" 今天加油 "]},
    })
    assert response.status_code == 200
    pack = response.json()["pack"]
    assert pack["name"] == "小橘"
    assert pack["personality"] == "安静"
    assert pack["accent"] == "#12AB34"
    assert pack["system_prompt"] == "陪伴用户"
    assert pack["mouth"] == {"x": 0.0, "y": 100.0}
    assert pack["lines"]["greeting"] == ["你好呀"]
    assert pack["lines"]["chatter"] == ["今天加油"]
    assert pack["lines"]["pat"] == ["呼噜呼噜～再摸一下！"]
    assert studio_client.put(url, json={"name": " ", "mouth": {"x": 42}}).status_code == 422
    assert studio_client.put(url, json={"accent": "#FF0000"}).status_code == 422
    assert studio_client.put("/api/characters/missing", json={"name": "小橘"}).status_code == 404
    assert studio_client.put(
        url, json={"name": "拦截"}, headers={"Origin": "https://example.com"},
    ).status_code == 403
    assert studio_client.get("/api/characters").json()["custom_packs"] == [pack]


def test_export_pack_round_trip(studio_client):
    url = "/api/characters/my_cat"
    update = studio_client.put(url, json={"name": "新小橘", "mouth": {"x": 21.5, "y": 63.2}})
    assert update.status_code == 200
    pack = update.json()["pack"]

    response = studio_client.get(f"{url}/export.zip")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["content-disposition"] == 'attachment; filename="my_cat.zip"'
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert set(archive.namelist()) == {
            "my_cat/manifest.json",
            *(f"my_cat/{name}" for name in pack["sprites"].values()),
        }
        manifest = json.loads(archive.read("my_cat/manifest.json"))
        assert manifest["name"] == pack["name"]
        assert manifest["mouth"] == pack["mouth"]

    assert studio_client.delete(url).status_code == 200
    assert studio_client.get(f"{url}/export.zip").status_code == 404
    imported = studio_client.post(
        "/api/characters/import",
        files={"file": ("my_cat.zip", response.content, "application/zip")},
    )
    assert imported.status_code == 201
    assert imported.json() == pack


def test_pack_studio_bindings():
    html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(encoding="utf-8")
    for binding in ("startPackAudition(pack.id)", "openPackEditor(pack)", "exportPackZip(pack.id)"):
        assert binding in html
