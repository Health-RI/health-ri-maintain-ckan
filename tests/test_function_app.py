from __future__ import annotations

import function_app


class FakeTimer:
    past_due = False


def test_timer_entrypoint_invokes_core(monkeypatch):
    called = {}

    def fake_run_from_env(logger=None):
        called["logger_name"] = logger.name

    monkeypatch.setattr(function_app, "run_from_env", fake_run_from_env)

    function_app.deduplicate_ckan(FakeTimer())

    assert called["logger_name"] == "ckan_dedup"
