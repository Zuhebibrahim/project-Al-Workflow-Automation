"""Runtime anomaly detector tests."""

from __future__ import annotations

from apps.api.app.security.anomaly import (
    AuthFailureBurstDetector,
    LlmCostSpikeDetector,
)


def test_llm_cost_spike_triggers_alert():
    detector = LlmCostSpikeDetector(window_seconds=60, threshold_usd=1.0)
    assert detector.record(0.4) is False
    assert detector.current_spend() == 0.4
    # Crossing the threshold should fire the spike alert exactly once.
    assert detector.record(0.7) is True
    # Subsequent recordings within the window should not re-fire.
    assert detector.record(0.5) is False


def test_auth_burst_detector_reports_count(monkeypatch):
    monkeypatch.setenv("AUTH_FAILURE_BURST_THRESHOLD", "3")
    monkeypatch.setenv("AUTH_FAILURE_BURST_WINDOW_SECONDS", "60")
    from apps.api.app.auth import _AUTH_FAILURE_HISTORY, _AUTH_FAILURE_LOCK
    from apps.api.app.config import reload_settings

    reload_settings()
    with _AUTH_FAILURE_LOCK:
        _AUTH_FAILURE_HISTORY.clear()
    detector = AuthFailureBurstDetector()
    import time

    with _AUTH_FAILURE_LOCK:
        for _ in range(4):
            _AUTH_FAILURE_HISTORY.append((time.time(), "10.0.0.1"))
    assert detector.snapshot("10.0.0.1").count == 4
    assert detector.is_bursting("10.0.0.1")
    assert not detector.is_bursting("10.0.0.2")


def test_connector_circuit_breaker_opens_and_resets(monkeypatch):
    monkeypatch.setenv("CONNECTOR_BREAKER_ERROR_THRESHOLD", "2")
    monkeypatch.setenv("CONNECTOR_BREAKER_WINDOW_SECONDS", "60")
    from apps.api.app.config import reload_settings
    from packages.connectors.security import get_circuit_breaker, reset_circuit_breaker

    reload_settings()
    reset_circuit_breaker()
    breaker = get_circuit_breaker()
    assert not breaker.is_open("org-a", "webhook")
    assert breaker.record_failure("org-a", "webhook") is False
    assert breaker.record_failure("org-a", "webhook") is True
    assert breaker.is_open("org-a", "webhook")
    breaker.record_success("org-a", "webhook")
    assert not breaker.is_open("org-a", "webhook")
