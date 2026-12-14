from __future__ import annotations

import io
import json
import shutil
import subprocess
import zipfile

import pytest
from fastapi.testclient import TestClient

from test_features import MINI_PNG, ROOT, client


@pytest.mark.parametrize(("action", "status"), [
    ("u_wave", 200),
    ("s_asleep", 200),
    ("happy", 200),
    ("codex_typing", 200),
    ("bad-id", 422),
    ("x_wave", 422),
    ("u_", 422),
    ("u_unknown_demo", 422),
])
def test_catalog_action_api(client: TestClient, action: str, status: int) -> None:
    response = client.post("/api/pet/action", json={"action": action})
    assert response.status_code == status
    if status == 200:
        assert response.json()["action"] == action


def test_import_pack_with_optional_sleep_sprite(client: TestClient) -> None:
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as pack:
        pack.writestr("manifest.json", json.dumps({"id": "sleepy_cat", "name": "困困猫"}))
        pack.writestr("idle.png", MINI_PNG)
        pack.writestr("sleep.png", MINI_PNG)

    response = client.post(
        "/api/characters/import",
        files={"file": ("sleepy_cat.zip", archive.getvalue(), "application/zip")},
    )
    assert response.status_code == 201
    assert response.json()["sprite_urls"]["sleep"] == "/custom-pets/sleepy_cat/sleep.png"


def test_catalog_sprite_hints() -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")

    script = """
    const assert = require("node:assert/strict");
    const art = require("./static/pet-art.js");
    require("./static/pet-catalog.js");
    const idle = "/custom-pets/sleepy_cat/idle.png";
    const sleep = "/custom-pets/sleepy_cat/sleep.png";
    art.registerCustomCharacters([{ id: "sleepy_cat", sprite_urls: { idle, sleep } }]);
    assert.equal(art.getPetSpriteUrl("sleepy_cat", "s_asleep"), sleep);
    assert.ok(art.renderPetSvg("sleepy_cat", "s_asleep").includes(sleep));
    assert.equal(art.getPetSpriteUrl("sleepy_cat", "u_wave"), idle);
    assert.ok(art.getPetSpriteUrl("codex", "s_asleep").endsWith("/codex/yawn.webp"));
    """
    subprocess.run([node, "-e", script], cwd=ROOT, check=True)


def test_import_pack_rejects_non_string_accent(client: TestClient) -> None:
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as pack:
        pack.writestr("manifest.json", json.dumps({"id": "bad_accent", "accent": 123}))
        pack.writestr("idle.png", MINI_PNG)
    response = client.post(
        "/api/characters/import",
        files={"file": ("bad_accent.zip", archive.getvalue(), "application/zip")},
    )
    assert response.status_code == 422


def test_backend_allowlist_matches_frontend_catalog() -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    from api.routes import _ALL_VALID_PET_ACTIONS
    proc = subprocess.run(
        [node, "-e", "const a=require('./static/pet-art.js');require('./static/pet-catalog.js');console.log(JSON.stringify(Object.keys(a.PET_ACTIONS)))"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    )
    frontend_ids = set(json.loads(proc.stdout))
    assert frontend_ids <= _ALL_VALID_PET_ACTIONS


def test_companion_regression_edge_tickle_gift_with_node() -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    script = r"""
    (async () => {
        const assert = require("node:assert/strict"), fs = require("node:fs"), vm = require("node:vm");
        const art = require("./static/pet-art.js"), behavior = require("./static/pet-behavior.js");
        let create, rafCalls = 0;
        vm.runInNewContext(fs.readFileSync("static/companion.js", "utf8"), {
            window: { DeskPetArt: art, DeskPetBehavior: behavior, innerWidth: 800, innerHeight: 600 },
            document: { addEventListener: (_, fn) => fn(), hidden: false },
            Alpine: { data: (_, fn) => { create = fn; } },
            matchMedia: () => ({ matches: true }),
            performance: { now: () => 0 },
            requestAnimationFrame: () => { rafCalls++; return 1; },
            cancelAnimationFrame: () => {}, setTimeout: () => 1, clearTimeout: () => {},
        });
        const pet = create();
        pet.platform = "other";
        pet.hoverStare = true;
        pet.tickling = true;
        assert.equal(pet.mood, "s_tickle");

        pet.getCompanionBounds = async () => ({ ok: true, x: 100, y: 200, width: 476, height: 524, screen_width: 800, screen_height: 900 });
        pet.moveCompanion = async (x, y) => ({ ok: true, x, y });
        await pet.startEdgeWalk("right");
        assert.equal(pet.edgeState, "clinging");
        assert.equal(rafCalls, 0);

        // Gift animation deferred when paused and played on resume
        let played = [];
        pet.playBehavior = (name) => {
            if (pet._paused) return false;
            played.push(name);
            return true;
        };
        pet._paused = true;
        pet.handleEvent({ event: "update.status", payload: { state: "available", latest_version: "9.9.9" } });
        assert.deepEqual(played, []);
        pet._paused = false;
        pet.pauseAnimations({ resetEdge: false });
        pet.resumeAnimations();
        assert.deepEqual(played, ["gift_open"]);
    })().catch((err) => { console.error(err); process.exitCode = 1; });
    """
    subprocess.run([node, "-e", script], cwd=ROOT, check=True)


def test_catalog_ui_bindings() -> None:
    companion = (ROOT / "static" / "companion.html").read_text(encoding="utf-8")
    settings = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    assert "sharedActionList" in companion
    assert "moodGroups" in companion
    assert "stateActions" in settings
    assert "catalogStatsText" in settings
    assert "downloadPackTemplate" in settings


def test_builtin_template_zip_can_be_downloaded_and_imported_directly(client: TestClient) -> None:
    tpl_resp = client.get("/api/characters/template.zip")
    assert tpl_resp.status_code == 200
    assert tpl_resp.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(tpl_resp.content)) as zf:
        names = set(zf.namelist())
        assert "my_cat_template/manifest.json" in names
        assert "my_cat_template/README-角色包制作说明.md" in names
        assert "my_cat_template/idle.png" in names
        assert "my_cat_template/sleep.png" in names

    import_resp = client.post(
        "/api/characters/import",
        files={"file": ("deskpet-character-template.zip", tpl_resp.content, "application/zip")},
    )
    assert import_resp.status_code == 201
    data = import_resp.json()
    assert data["id"] == "my_cat"
    assert set(data["sprite_urls"]) >= {"idle", "blink", "full", "pat", "sleep"}


def test_canvas_fx_avoid_raw_os_color_emojis() -> None:
    """Canvas FX glyphs/badges must avoid OS color emojis (e.g. 👋/🚀/👀) that clash with anime sprites."""
    import re

    emoji_re = re.compile(r"[\U0001F300-\U0001FAFF\u23F8\u2600-\u2604\u2615\u2728\uFE0F]")
    for rel in ("static/pet-catalog.js", "static/pet-animator.js", "static/pet-fx.js"):
        for lineno, line in enumerate((ROOT / rel).read_text(encoding="utf-8").splitlines(), 1):
            if any(token in line for token in ("symbols(", "glyphs:", "badge(", "codex_praise:", "claude_read:")):
                assert not emoji_re.search(line), f"Raw color emoji in canvas FX at {rel}:{lineno}: {line.strip()}"
