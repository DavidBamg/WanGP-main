import json
from types import SimpleNamespace
from unittest.mock import patch

import gradio as gr
import pytest

from shared.gradio.app_bar import AppBar


def _app_bar():
    app_bar = AppBar.__new__(AppBar)
    app_bar.app = SimpleNamespace(
        wgp_globals={"get_model_name": lambda model_type: f"Display {model_type}"}
    )
    return app_bar


def test_runtime_status_reports_active_and_previous_durations(monkeypatch):
    monkeypatch.setattr("shared.gradio.app_bar.time.time", lambda: 101.75)

    result = json.loads(
        _app_bar()._runtime_status(
            "{}",
            {
                "gen": {
                    "in_progress": True,
                    "generation_started_at": 100,
                    "last_generation_duration": 8.5,
                    "last_generation_status": "running",
                    "loaded_model_type": "test-model",
                }
            },
        )
    )

    assert result["active"] is True
    assert result["elapsed"] == 1
    assert result["previousElapsed"] == 8
    assert result["status"] == "running"
    assert result["model"] == "Display test-model"


def test_runtime_resource_metrics_are_queried_only_when_requested():
    with patch.object(AppBar, "_resource_metrics", return_value={"cpu": "12%"}) as metrics:
        app_bar = _app_bar()
        state = {"gen": {"in_progress": False, "last_generation_status": "idle"}}

        assert "metrics" not in json.loads(app_bar._runtime_status("{}", state))
        metrics.assert_not_called()
        assert json.loads(app_bar._runtime_status('{"metrics":true}', state))["metrics"] == {"cpu": "12%"}
        metrics.assert_called_once_with(state)


def test_temporary_mode_enable_fails_closed():
    state = {"gen": {}}

    with pytest.raises(gr.Error, match="file-based writers"):
        AppBar._set_temporary_mode('{"enabled":true}', state)

    assert state["gen"].get("temporary_mode") is None


def test_stop_generation_rejects_idle_state_without_aborting():
    app_bar = _app_bar()
    app_bar.app.wgp_globals["abort_generation"] = lambda *args, **kwargs: pytest.fail("idle generation must not be aborted")

    with pytest.raises(gr.Error, match="No generation is currently running"):
        app_bar._stop_generation("{}", {"gen": {"in_progress": False}})
