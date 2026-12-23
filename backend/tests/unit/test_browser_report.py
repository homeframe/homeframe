"""The page's heartbeat account is untrusted input: known fields, bounded."""

from homeframe.api.panel_ws import browser_report


def test_keeps_known_fields_and_types():
    report = browser_report({
        "screensaver": "black", "face": "night", "dashboard_id": "kitchen", "page_id": "home",
        "active": True, "idle_ms": 1234, "viewport": {"w": 1920, "h": 1080, "dpr": 1},
    })
    assert report["screensaver"] == "black"
    assert report["face"] == "night"
    assert report["active"] is True
    assert report["idle_ms"] == 1234
    assert report["viewport"] == {"w": 1920, "h": 1080, "dpr": 1}
    assert report["reported_at"]


def test_drops_unknown_keys_and_clips_hostile_values():
    report = browser_report({
        "screensaver": "x" * 500, "active": "yes", "idle_ms": -5, "evil": {"a": 1},
        "viewport": {"w": 10**9, "h": "tall", "dpr": True},
    })
    assert "evil" not in report
    assert len(report["screensaver"]) == 32
    assert report["active"] is None
    assert report["idle_ms"] == 0
    assert report["viewport"] == {"w": 10_000, "h": None, "dpr": None}


def test_keeps_the_layer_invariant_report_bounded():
    long_text = "House (page) shown: inert" + "x" * 900
    report = browser_report({"layer_violations": 3, "layer_violation": long_text})
    assert report["layer_violations"] == 3
    assert len(report["layer_violation"]) == 300
    assert browser_report({"layer_violations": "lots"})["layer_violations"] is None


def test_tolerates_a_missing_or_malformed_viewport():
    empty = {"w": None, "h": None, "dpr": None}
    assert browser_report({"viewport": "1920x1080"})["viewport"] == empty
    assert browser_report({})["screensaver"] is None


def test_the_service_worker_is_stamped_and_safe():
    from homeframe.api.service_worker import service_worker_source

    source = service_worker_source("abc123")
    assert "const BUILD = 'abc123'" in source
    # A build id is not trusted into a JS string literal as-is.
    assert "'; alert(1); '" not in service_worker_source("'; alert(1); '")
    # Never caches or answers anything but GETs on its own origin.
    assert "request.method !== 'GET'" in source
    assert "/ws/" not in source


def test_the_hand_gestures_recognizer_cache_is_named_for_its_version(tmp_path):
    """#241: the recognizer's own cache, keyed by the build's version.json;
    no file, or a bad one, is a key that matches nothing kept."""
    from homeframe.api.service_worker import MEDIAPIPE_VERSION, mediapipe_key, service_worker_source

    source = service_worker_source("b", "1.5.0-abc")
    assert "const MEDIAPIPE = MEDIAPIPE_PREFIX + '1.5.0-abc'" in source
    assert "MEDIAPIPE_PREFIX + 'none'" in service_worker_source("b")
    assert "x'; alert(1)" not in service_worker_source("b", "x'; alert(1)")
    assert mediapipe_key(tmp_path) == ""
    (tmp_path / MEDIAPIPE_VERSION).parent.mkdir(parents=True)
    (tmp_path / MEDIAPIPE_VERSION).write_text("not json")
    assert mediapipe_key(tmp_path) == ""
    (tmp_path / MEDIAPIPE_VERSION).write_text('{"key": "1.5.0-aaaa"}')
    assert mediapipe_key(tmp_path) == "1.5.0-aaaa"


def test_the_offline_page_is_kept_with_the_shell():
    """A cold boot with the server away shows the waiting page, from the cache
    the worker filled at install — its stylesheet and script with it."""
    from homeframe.api.service_worker import service_worker_source

    source = service_worker_source("abc123")
    for path in (
        "/pages/offline.html",
        "/pages/offline.css",
        "/pages/offline.js",
        "/pages/wall-boot.js",
    ):
        assert f"'{path}'" in source
    assert "cache.match('/pages/offline.html')" in source
