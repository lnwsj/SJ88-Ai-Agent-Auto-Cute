"""MCP JSON-RPC edge cases: unknown tool, missing args, patch without cache, huge payload."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from .conftest import REPO_ROOT


@pytest.fixture()
def mcp_mod(monkeypatch):
    monkeypatch.setenv("AUTOCUTE_SKIP_WHISPER_WARM", "1")
    spec = importlib.util.spec_from_file_location("mcp_server_edge", REPO_ROOT / "scripts" / "mcp_server.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _tool_call(mcp_mod, req_id: int, name: str, arguments: dict | None = None) -> dict:
    return mcp_mod.handle_rpc_request({
        "jsonrpc": "2.0",
        "id": req_id,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments or {}},
    })


def test_mcp_unknown_tool_returns_is_error(mcp_mod):
    resp = _tool_call(mcp_mod, 10, "autocute_does_not_exist", {})
    assert resp["result"]["isError"] is True
    body = json.loads(resp["result"]["content"][0]["text"])
    assert body["ok"] is False
    assert "Unknown tool" in body["error"]


def test_mcp_unknown_method_returns_jsonrpc_error(mcp_mod):
    resp = mcp_mod.handle_rpc_request({
        "jsonrpc": "2.0",
        "id": 11,
        "method": "tools/explode",
        "params": {},
    })
    assert resp["error"]["code"] == -32601
    assert "Method not found" in resp["error"]["message"]


def test_mcp_audition_missing_text_is_error(mcp_mod):
    resp = _tool_call(mcp_mod, 12, "autocute_audition", {"output_dir": "output"})
    assert resp["result"]["isError"] is True
    body = json.loads(resp["result"]["content"][0]["text"])
    assert body["ok"] is False
    assert "text" in body["error"].lower() or "KeyError" in body["error"] or "'text'" in body["error"]


def test_mcp_patch_missing_cache_dir_is_error(mcp_mod):
    resp = _tool_call(mcp_mod, 13, "autocute_patch", {"output_dir": "output", "cover_style": "yellow_flash"})
    assert resp["result"]["isError"] is True
    body = json.loads(resp["result"]["content"][0]["text"])
    assert body["ok"] is False
    assert "cache_dir" in body["error"] or "KeyError" in body["error"]


def test_mcp_patch_without_state_json_is_error(mcp_mod, tmp_path: Path):
    empty_cache = tmp_path / "empty_cache"
    empty_cache.mkdir()
    resp = _tool_call(mcp_mod, 14, "autocute_patch", {
        "cache_dir": str(empty_cache),
        "output_dir": str(tmp_path / "out"),
        "cover_style": "yellow_flash",
    })
    assert resp["result"]["isError"] is True
    body = json.loads(resp["result"]["content"][0]["text"])
    assert body["ok"] is False
    assert "state.json" in body["error"]


def test_mcp_huge_manifest_payload_serializes(mcp_mod, monkeypatch):
    huge = {
        "ok": True,
        "schema": "sj88.autocute.manifest.v1",
        "outputs": [
            {
                "index": i,
                "final_mp4": f"output/clip_{i:04d}.mp4",
                "display_script": ("ซอสเผ็ดอร่อยมาก " * 40).strip(),
                "qa": {"passed": True, "errors": [], "warnings": [f"w{j}" for j in range(20)]},
            }
            for i in range(80)
        ],
        "errors": [],
    }

    monkeypatch.setattr(mcp_mod, "run_autocute", lambda cfg: huge)
    resp = _tool_call(mcp_mod, 15, "autocute_render", {
        "input_path": "input",
        "output_dir": "output",
        "platform": "tiktok",
    })
    assert resp["result"]["isError"] is False
    text = resp["result"]["content"][0]["text"]
    assert len(text) > 20_000
    parsed = json.loads(text)
    assert parsed["ok"] is True
    assert len(parsed["outputs"]) == 80
