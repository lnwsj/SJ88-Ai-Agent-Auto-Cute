from pathlib import Path
import importlib.util

from sj88_autocute.config_model import AutoCuteConfig
from sj88_autocute.subtitles import write_ass


def test_default_subtitle_size_and_explicit_auto(tmp_path: Path):
    cfg = AutoCuteConfig(input_path=tmp_path, output_dir=tmp_path)
    assert cfg.font_size == 140
    cues = [{"text": "สวัสดี", "start": 0.2, "end": 1.5, "words": []}]
    default = write_ass(cues, tmp_path / "default.ass", width=1080, height=1920)
    automatic = write_ass(cues, tmp_path / "auto.ass", width=1080, height=1920, font_size=0)
    assert default["font_size"] == 140
    assert automatic["font_size"] != 140


def test_mcp_render_and_patch_forward_font_size(monkeypatch):
    script = Path(__file__).resolve().parents[2] / "scripts" / "mcp_server.py"
    spec = importlib.util.spec_from_file_location("mcp_subtitle_size", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "run_autocute", lambda cfg: cfg.font_size)
    monkeypatch.setattr(module, "run_patch", lambda *args, **kwargs: kwargs["font_size"])
    assert module._dispatch_tool("autocute_render", {}) == 140
    assert module._dispatch_tool("autocute_render", {"font_size": 0}) == 0
    assert module._dispatch_tool("autocute_patch", {"cache_dir": "cache", "font_size": 140}) == 140
