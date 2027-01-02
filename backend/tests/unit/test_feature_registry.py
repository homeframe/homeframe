"""The feature registry (homeframe/features/registry.yaml) holds together.

The registry is data: every feature Homeframe offers, its tier, and what each
one needs in the household's homelab, with how the server can tell whether a
dependency is missing, set up or working. The admin and the status endpoint
read it; these tests keep it consistent with itself and with the help articles
in docs/help, which every badge links to. The schema is described at the top of
the registry and in docs/FEATURES.md.
"""

from __future__ import annotations

import copy
import json
import re
from functools import lru_cache
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = ROOT / "backend" / "homeframe" / "features" / "registry.yaml"
HELP = ROOT / "docs" / "help"
FEATURES_DOC = ROOT / "docs" / "FEATURES.md"

pytestmark = pytest.mark.skipif(
    not HELP.is_dir(), reason="only the backend is here (an installed package)"
)

TIERS = {"core", "recommended", "optional"}
DEVICES = {"wall", "tablet", "tv", "phone", "eink", "touch", "speaker", "admin"}
KINDS = {
    "homeassistant", "ha_integration", "service", "hardware",
    "network", "device_app", "hook", "sensor_role",
}
# Every way the server can look for a dependency. The consumer (the admin
# build's detector runtime) implements each; a new method is added here and
# there together.
METHODS = {
    "ha_connected",           # Homeframe's own Home Assistant connection is up
    "ha_version",             # Home Assistant reports at least `min`
    "ha_integration",         # a config entry, or any entity, of `domain` (any of `domains`)
    "ha_entity_domain",       # at least `min_count` (default 1) usable entities in `domain`
    "ha_device_class",        # an entity of `domain` with one of `device_classes`
    "ha_entity_pattern",      # an entity whose id matches the glob `pattern`
    "ha_service",             # `domain`.`service` is registered in Home Assistant
    "ha_event_seen",          # Homeframe has heard `event` on the bus
    "service_record",         # Homeframe's connection record `record` (saved, live check)
    "setting_set",            # every setting in `keys` (any of `any_keys`) has a value
    "hook_set",               # the Your-own-scripts hook `hook` names a script
    "url_reachable",          # the address in setting `key` answers over HTTP(S)
    "screen_kind",            # at least one screen of `kind` is paired
    "screen_reports",         # a paired screen reports capability `capability`
    "role_assigned",          # a person or room has `role` set (area sensor, bed sensor...)
    "frigate_config",         # Frigate's /api/config has `path` truthy
    "frigate_api",            # Frigate's `endpoint` returns a non-empty answer
    "request_header",         # the admin's own request carries `header` (True or unknown)
    "proxy_seen",             # a trusted proxy forwarded a request lately (`what`)
    "server_check",           # a check of the server itself, named `check`
    "manual",                 # cannot be detected: the admin asks the user to confirm
    "any_of",                 # any of the nested `checks` passes
    "all_of",                 # every nested `check` passes
}
STAGES = {"found", "configured", "working"}
ID = re.compile(r"^[a-z][a-z0-9_]*$")
# The no-PII rule: nothing in the registry or the articles names a real address.
IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


@lru_cache(maxsize=1)
def _parsed(text: str) -> dict:
    return yaml.safe_load(text)


def _registry() -> dict:
    # Parsing it takes 0.6 s and one test asks 33 times (21 s on the runner):
    # parsed once per text, and each caller gets a copy of its own to change.
    return copy.deepcopy(_parsed(REGISTRY.read_text()))


def _features() -> list[dict]:
    return _registry()["features"]


def _deps() -> dict[str, dict]:
    return {d["id"]: d for d in _registry()["dependencies"]}


def _article(name: str) -> Path:
    return HELP / f"{name}.md"


def _check_detect(check: dict, where: str) -> None:
    assert isinstance(check, dict), f"{where}: a check is a mapping"
    method = check.get("method")
    assert method in METHODS, f"{where}: unknown detect method {method!r}"
    if method in {"any_of", "all_of"}:
        nested = check.get("checks")
        assert nested and isinstance(nested, list), f"{where}: {method} needs checks"
        for i, sub in enumerate(nested):
            _check_detect(sub, f"{where}.checks[{i}]")
    if method == "ha_integration":
        assert check.get("domain") or check.get("domains"), f"{where}: needs domain(s)"
    if method in {"ha_entity_domain", "ha_device_class", "ha_service"}:
        assert check.get("domain"), f"{where}: needs domain"
    if method == "service_record":
        assert check.get("record"), f"{where}: needs record"
    if method == "setting_set":
        assert check.get("keys") or check.get("any_keys"), f"{where}: needs keys"
    if method == "hook_set":
        assert check.get("hook"), f"{where}: needs hook"
    if method == "manual":
        assert check.get("ask"), f"{where}: a manual check says what to ask"


def _check_stages(detect: dict, where: str) -> None:
    assert isinstance(detect, dict) and detect, f"{where}: detect is a non-empty mapping"
    assert set(detect) <= STAGES, f"{where}: detect stages are {sorted(STAGES)}"
    for stage, check in detect.items():
        _check_detect(check, f"{where}.{stage}")


def test_the_registry_has_a_schema_version_and_both_lists() -> None:
    reg = _registry()
    assert reg["schema"] == "homeframe-features/v1"
    assert reg["features"] and reg["dependencies"]


def test_ids_are_unique_and_well_formed() -> None:
    for kind in ("features", "dependencies"):
        ids = [x["id"] for x in _registry()[kind]]
        assert len(ids) == len(set(ids)), f"duplicate {kind} ids"
        assert all(ID.match(i) for i in ids), f"bad {kind} id in {ids}"


def test_every_dependency_is_described_and_can_be_detected() -> None:
    for dep in _deps().values():
        where = f"dependency {dep['id']}"
        for field in ("name", "what_it_is", "why_you_might_want_it", "setup_link", "help_article"):
            assert dep.get(field), f"{where}: missing {field}"
        assert dep["kind"] in KINDS, f"{where}: kind {dep.get('kind')!r}"
        assert dep["setup_link"].startswith(("https://", "help:")), f"{where}: setup_link"
        _check_stages(dep["detect"], where)


def test_every_dependency_has_a_help_article() -> None:
    for dep in _deps().values():
        assert _article(dep["help_article"]).is_file(), (
            f"dependency {dep['id']}: docs/help/{dep['help_article']}.md is missing"
        )


def test_every_feature_references_known_dependencies() -> None:
    deps = _deps()
    for feat in _features():
        for ref in feat.get("depends_on", []):
            ids = ref.get("any_of") or [ref.get("id")]
            for dep_id in ids:
                assert dep_id in deps, f"feature {feat['id']}: unknown dependency {dep_id!r}"


def test_every_feature_is_described() -> None:
    for feat in _features():
        where = f"feature {feat['id']}"
        for field in ("name", "summary", "tier", "devices", "enable", "help_article"):
            assert feat.get(field), f"{where}: missing {field}"
        assert feat["tier"] in TIERS, f"{where}: tier {feat['tier']!r}"
        assert set(feat["devices"]) <= DEVICES, f"{where}: devices {feat['devices']}"
        article = feat["help_article"]
        assert _article(article).is_file(), f"{where}: no article {article}"


def test_every_dependency_reference_explains_itself() -> None:
    for feat in _features():
        for ref in feat.get("depends_on", []):
            where = f"feature {feat['id']} -> {ref.get('id') or ref.get('any_of')}"
            assert isinstance(ref.get("required"), bool), f"{where}: required is true or false"
            assert ref.get("user_explanation"), f"{where}: missing user_explanation"
            assert ref.get("when_missing"), f"{where}: missing when_missing"
            if not ref["required"]:
                assert ref.get("adds"), f"{where}: an optional dependency says what it adds"
            if "help_article" in ref:
                assert _article(ref["help_article"]).is_file(), f"{where}: no article"
            if "detect" in ref:
                _check_stages(ref["detect"], where)


def test_core_features_need_nothing_beyond_the_core() -> None:
    deps = _deps()
    for feat in _features():
        if feat["tier"] != "core":
            continue
        for ref in feat.get("depends_on", []):
            if not ref["required"]:
                continue
            for dep_id in ref.get("any_of") or [ref["id"]]:
                assert deps[dep_id].get("core"), (
                    f"core feature {feat['id']} requires {dep_id}, which is not core"
                )


def test_feature_dependencies_on_features_exist() -> None:
    ids = {f["id"] for f in _features()}
    for feat in _features():
        for other in feat.get("builds_on", []):
            assert other in ids, f"feature {feat['id']}: builds_on unknown feature {other!r}"


def test_every_dependency_is_used_or_says_why_not() -> None:
    used = set()
    for feat in _features():
        for ref in feat.get("depends_on", []):
            used.update(ref.get("any_of") or [ref["id"]])
    for dep in _deps().values():
        assert dep["id"] in used or dep.get("core") or dep.get("used_by_setup"), (
            f"dependency {dep['id']} is used by no feature"
        )


def test_the_catalog_document_lists_every_feature() -> None:
    doc = FEATURES_DOC.read_text()
    for feat in _features():
        assert f"`{feat['id']}`" in doc, f"docs/FEATURES.md does not list {feat['id']}"


def test_no_addresses_or_emails_in_the_registry_or_help() -> None:
    texts = {"registry.yaml": REGISTRY.read_text()}
    texts.update({p.name: p.read_text() for p in HELP.glob("*.md")})
    for name, text in texts.items():
        assert not IPV4.search(text), f"{name}: contains an IP address"
        assert not EMAIL.search(text), f"{name}: contains an email address"


def test_help_articles_link_only_to_articles_that_exist() -> None:
    link = re.compile(r"\]\(([a-z0-9-]+)\.md(?:#[^)]*)?\)")
    for page in HELP.glob("*.md"):
        for target in link.findall(page.read_text()):
            assert _article(target).is_file(), f"{page.name} links to missing {target}.md"


MATURITIES = {"stable", "beta"}
# What docs/ROADMAP.md and the competitive analysis mark as built but not yet
# run on a real device. A feature leaves this set only when it has, with the
# docs (FEATURES.md, HARDWARE.md) changed in the same commit.
BETA = {"tablet_app", "tablet_presence", "eink_displays", "esp_touchscreens",
        "countdowns", "ai_assistants", "frames",
        "wall_camera", "tablet_speaker", "ok_to_wake", "household_report", "youtube_wall",
        "music_follow", "kids_drawings", "trash_day", "pets_fed", "inbox_wall", "screen_sound",
        "custom_tiles", "live_tv", "sports", "packages",
        "house_guide", "library_rows", "twitch_live", "event_leave_by", "allowance_money",
        "guest_wifi", "air_quality", "sensor_chores", "energy_screens", "internet_time",
        "game_mode", "custom_links", "guest_staying",
        "party_games", "game_packages", "home_meal_plan", "synology_albums", "heating_schedule",
        "frame_tv_art"}


def test_every_feature_declares_its_maturity() -> None:
    for feat in _features():
        where = f"feature {feat['id']}"
        assert feat.get("maturity") in MATURITIES, f"{where}: maturity is stable or beta"
        note = str(feat.get("maturity_note") or "").strip()
        if feat["maturity"] == "beta":
            assert note, f"{where}: a beta feature says why in maturity_note"
            # Says what has not happened yet, in the household's words.
            assert "not yet" in note, f"{where}: the note says what has not run on a real device"
            assert "GitHub" in note, f"{where}: the note says how to report"
        else:
            assert not note, f"{where}: a stable feature has no maturity_note"


STANDALONE = {"full", "limited", "no"}


def test_every_feature_says_how_much_works_without_home_assistant() -> None:
    for feat in _features():
        where = f"feature {feat['id']}"
        assert feat.get("standalone") in STANDALONE, f"{where}: standalone is full, limited or no"
        note = str(feat.get("standalone_note") or "").strip()
        assert bool(note) == (feat["standalone"] == "limited"), (
            f"{where}: only a limited feature has a standalone_note, and it must"
        )
        if feat["standalone"] == "full":
            # Nothing it requires may be Home Assistant's.
            for ref in feat.get("depends_on", []):
                if not ref["required"]:
                    continue
                ids = ref.get("any_of") or [ref["id"]]
                kinds = {_deps()[i]["kind"] for i in ids}
                assert kinds - {"homeassistant", "ha_integration"}, (
                    f"{where}: full without Home Assistant, but it requires {ids}"
                )


def test_the_beta_set_is_what_has_not_run_on_a_real_device() -> None:
    assert {f["id"] for f in _features() if f["maturity"] == "beta"} == BETA


def test_the_loader_carries_maturity_and_rejects_a_bad_one() -> None:
    from homeframe.features import registry

    reg = registry.load()
    assert reg.features["tablet_presence"].beta
    assert reg.features["tablet_presence"].maturity_note.startswith("Counting people")
    assert reg.features["boards"].maturity == "stable"
    assert reg.features["boards"].maturity_note == ""

    def one(**extra: object) -> dict:
        return {
            "schema": registry.SCHEMA,
            "dependencies": [],
            "features": [{"id": "x", "name": "X", "tier": "optional", **extra}],
        }

    # Left out: stable (a hand-made registry in a test, never the shipped one).
    assert registry.parse(one()).features["x"].maturity == "stable"
    with pytest.raises(ValueError, match="maturity"):
        registry.parse(one(maturity="alpha"))
    with pytest.raises(ValueError, match="maturity_note"):
        registry.parse(one(maturity="beta"))
    with pytest.raises(ValueError, match="maturity_note"):
        registry.parse(one(maturity="beta", maturity_note="   "))


def test_the_catalog_document_marks_every_beta_feature() -> None:
    doc = FEATURES_DOC.read_text()
    for feat in _features():
        heading = f"### {feat['name']} (`{feat['id']}`)"
        assert heading in doc, f"docs/FEATURES.md has no section {heading}"
        section = doc.split(heading, 1)[1].split("\n### ", 1)[0]
        marked = "**Beta:**" in section
        assert marked == (feat["maturity"] == "beta"), (
            f"docs/FEATURES.md: {feat['id']} is {feat['maturity']}, the section says otherwise"
        )


def test_every_feature_name_is_in_the_admins_catalog() -> None:
    """The admin says a feature's name in its language (#239) from
    `admin.featureName.<id>`, the English words being the registry's own."""
    catalog = json.loads((ROOT / "frontend/src/i18n/en/admin/featureName.json").read_text())
    want = {f"admin.featureName.{feat['id']}": feat["name"] for feat in _features()}
    assert catalog == want, "en/admin/featureName.json: write it from registry.yaml"


def test_every_dependency_name_is_in_the_admins_catalog() -> None:
    """Settings → Connections says a connection's name in the admin's
    language (#332) from `admin.depName.<id>`, the English words being the
    registry's own; every translated admin catalog names each one."""
    catalog = json.loads((ROOT / "frontend/src/i18n/en/admin/depName.json").read_text())
    want = {f"admin.depName.{dep_id}": dep["name"] for dep_id, dep in _deps().items()}
    assert catalog == want, "en/admin/depName.json: write it from registry.yaml"
    for lang in ("ar", "de"):
        words = json.loads((ROOT / f"frontend/src/i18n/{lang}/admin/depName.json").read_text())
        missing = sorted(set(want) - set(words))
        assert missing == [], f"{lang}/admin/depName.json misses connection names"


def test_every_dependency_name_in_a_sentence_is_in_the_admins_catalog() -> None:
    """"How to set up a smart plug" says the connection's name the way a
    sentence does (#332), from `admin.depNameInSentence.<id>`: the English
    words are the server's own `in_sentence`, and every translated admin
    catalog says each one in its language."""
    from homeframe.api.features import in_sentence

    part = "admin/depNameInSentence.json"
    catalog = json.loads((ROOT / f"frontend/src/i18n/en/{part}").read_text())
    want = {f"admin.depNameInSentence.{i}": in_sentence(d["name"]) for i, d in _deps().items()}
    assert catalog == want, f"en/{part}: write it from registry.yaml through in_sentence"
    for lang in ("ar", "de"):
        words = json.loads((ROOT / f"frontend/src/i18n/{lang}/{part}").read_text())
        assert sorted(set(want) - set(words)) == [], f"{lang}/{part} misses connection names"


def test_what_the_server_says_of_a_feature_is_in_the_admins_catalog() -> None:
    """A feature's summary, where it is set up, why it needs a connection and
    what a met one adds, its beta and no-Home-Assistant notes, and what each
    connection is and why you might want it come from /api/features in
    English; the admin says them in its language (#332) from
    `admin.featureSummary.<id>`, `admin.featureWhere.<id>`,
    `admin.featureNeed.<feature>.<dependency>` and
    `admin.featureAdds.<feature>.<dependency>` (a need of several, by its
    first), `admin.featureBeta.<id>`, `admin.featureSolo.<id>`,
    `admin.depWhat.<id>` and `admin.depWhy.<id>`. The English is the server's
    own, word for word (the admin does not bundle it:
    frontend/src/i18n/en/admin.ts SERVER_SAID), and every translated admin
    catalog says each one."""
    from homeframe.features import registry

    reg = registry.load()
    features = list(reg.features.values())
    want = {
        "featureSummary": {f"admin.featureSummary.{f.id}": f.summary for f in features},
        "featureWhere": {f"admin.featureWhere.{f.id}": f.where for f in features if f.where},
        "featureNeed": {
            f"admin.featureNeed.{f.id}.{need.ids[0]}": need.explanation
            for f in features
            for need in f.needs
            if need.explanation
        },
        "featureAdds": {
            f"admin.featureAdds.{f.id}.{need.ids[0]}": need.adds
            for f in features
            for need in f.needs
            if need.adds
        },
        "featureBeta": {
            f"admin.featureBeta.{f.id}": f.maturity_note for f in features if f.maturity_note
        },
        "featureSolo": {
            f"admin.featureSolo.{f.id}": f.standalone_note for f in features if f.standalone_note
        },
        "depWhat": {
            f"admin.depWhat.{d.id}": d.what_it_is for d in reg.dependencies.values() if d.what_it_is
        },
        "depWhy": {f"admin.depWhy.{d.id}": d.why for d in reg.dependencies.values() if d.why},
    }
    need_keys = [f"{f.id}.{need.ids[0]}" for f in features for need in f.needs]
    assert len(need_keys) == len(set(need_keys)), "two needs of a feature start with one dependency"
    for group, words in want.items():
        part = f"admin/{group}.json"
        catalog = json.loads((ROOT / f"frontend/src/i18n/en/{part}").read_text())
        assert catalog == words, f"en/{part}: write it from registry.yaml"
        for lang in ("ar", "de"):
            said = json.loads((ROOT / f"frontend/src/i18n/{lang}/{part}").read_text())
            assert sorted(set(words) - set(said)) == [], f"{lang}/{part} misses some"
            assert sorted(set(said) - set(words)) == [], f"{lang}/{part} has dropped ids"


def test_where_a_feature_is_set_up_names_the_admins_own_areas_and_tabs() -> None:
    """A "where" that starts at an admin area says it as the nav does (#332:
    "Household → Where is everyone" was a People tab, "Screens → Seasons" a
    Household one, "Household → Rooms" an area of its own): the step after an
    area is never another area, nor a tab of another area only."""
    from homeframe.features import registry

    nav = json.loads((ROOT / "frontend/src/i18n/en/admin/nav.json").read_text())
    areas = {
        nav[f"admin.nav.{area}.label"]: area
        for area in ("screens", "rooms", "people", "design", "household", "automations", "settings")
    }
    tabs = {
        area: {words for key, words in nav.items() if key.startswith(f"admin.nav.{area}.tab.")}
        for area in areas.values()
    }
    wrong = []
    for f in registry.load().features.values():
        for part in re.split(r"; |, then |, or |\(|: ", f.where):
            steps = [step.strip(" )") for step in part.split("→")]
            if len(steps) < 2 or steps[0] not in areas:
                continue
            area, step = areas[steps[0]], steps[1]
            elsewhere = any(step in words for other, words in tabs.items() if other != area)
            if (step in areas and step != steps[0]) or (elsewhere and step not in tabs[area]):
                wrong.append(f"{f.id}: {part.strip()}")
    assert wrong == [], "a where puts a tab or an area under another area"


def test_the_where_check_catches_the_old_paths() -> None:
    """The check above, on the paths #332 found wrong."""
    nav = json.loads((ROOT / "frontend/src/i18n/en/admin/nav.json").read_text())
    assert nav["admin.nav.people.tab.where.label"] == "Where is everyone"
    assert nav["admin.nav.household.tab.seasons.label"] == "Seasons"
    assert nav["admin.nav.rooms.label"] == "Rooms"
    where = json.loads((ROOT / "frontend/src/i18n/en/admin/featureWhere.json").read_text())
    for old in ("Household → Where is everyone", "Screens → Seasons", "Household → Rooms"):
        assert all(old not in path for path in where.values()), old
