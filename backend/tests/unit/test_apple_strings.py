"""The iPhone, iPad and Apple TV apps' words (ios-app/, String Catalogs).

Xcode builds a catalog with a hole in it without a word, and the app then says
English in the middle of a German screen. Here every catalog has to hold every
language the project names, with English's own placeholders and plural forms,
and every id the code says has to be in its target's catalog.
"""

from __future__ import annotations

import json
import plistlib
import re
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[3] / "ios-app"
CATALOGS = sorted(
    p.relative_to(APP).as_posix() for p in APP.rglob("*.xcstrings") if "build" not in p.parts
)

#: The languages of the apps: the project's known regions (docs/TRANSLATING.md, "Apple apps").
LANGUAGES = {"ar", "de", "en", "sv"}
#: Drafts no native speaker has read yet: Xcode lists them for review.
UNREVIEWED = {"ar", "de", "sv"}
#: The plural forms each language needs for whole numbers (CLDR).
PLURALS = {
    "ar": {"one", "two", "few", "many", "other"},
    "de": {"one", "other"},
    "en": {"one", "other"},
    "sv": {"one", "other"},
}
#: Forms a language may leave out: Arabic's zero is said as "other" without one.
OPTIONAL = {"ar": {"zero"}}

#: Each target's folders, and the catalog its code reads (Homeframe.xcodeproj's own folders).
TARGETS = {
    "Homeframe/Localizable.xcstrings": ("Homeframe", "Common"),
    "HomeframeShare/Localizable.xcstrings": ("HomeframeShare",),
    "HomeframeWidgets/Localizable.xcstrings": ("HomeframeWidgets",),
    "HomeframeTV/Localizable.xcstrings": ("HomeframeTV", "Common", "TVShared"),
    "HomeframeTVTopShelf/Localizable.xcstrings": ("HomeframeTVTopShelf",),
}
#: Info.plist texts a person reads, and the catalog that translates them.
PLISTS = {
    "Config/Info.plist": "Homeframe/InfoPlist.xcstrings",
    "Config/TVInfo.plist": "HomeframeTV/InfoPlist.xcstrings",
}

PLACEHOLDER = re.compile(r"%(?:\d+\$)?(?:lld|ld|d|@|s|f)|%%|\$\{\w+\}|\{\w+\}")
SAID = re.compile(
    r'(?:String\(\s*localized:|NSLocalizedString\(|LocalizedStringResource\()\s*"([^"\\]+)"'
)


def once(pairs: list[tuple[str, object]]) -> dict:
    """An object whose every key is there once: a merge can leave one in twice, and
    a JSON reader then drops the first without a word."""
    names = [name for name, _ in pairs]
    twice = sorted({name for name in names if names.count(name) > 1})
    assert not twice, f"in the file twice: {twice}"
    return dict(pairs)


def entries(catalog: str) -> dict:
    text = (APP / catalog).read_text(encoding="utf-8")
    return json.loads(text, object_pairs_hook=once)["strings"]


def units(localization: dict) -> dict[str, dict]:
    """A language's string units by plural form; "" for a string with none."""
    if "stringUnit" in localization:
        return {"": localization["stringUnit"]}
    return {
        form: value["stringUnit"] for form, value in localization["variations"]["plural"].items()
    }


def gaps(strings: dict) -> list[str]:
    """What is wrong with a catalog's strings, a line each."""
    found = []
    for key, entry in strings.items():
        localizations = entry.get("localizations", {})
        for language in sorted(LANGUAGES - set(localizations)):
            found.append(f"{key}: no {language}")
        for language in sorted(set(localizations) - LANGUAGES):
            found.append(f"{key}: {language} is not a language of the apps")
        if "en" not in localizations:
            continue
        english = units(localizations["en"])
        # Every English form holds the same placeholders; one is enough to compare with.
        wanted = sorted(
            PLACEHOLDER.findall(english.get("other", english.get("", {})).get("value", ""))
        )
        for language, localization in localizations.items():
            said = units(localization)
            forms = PLURALS.get(language, set()) if "" not in english else {""}
            if set(said) - OPTIONAL.get(language, set()) != forms:
                found.append(f"{key}: {language} has the forms {sorted(said)}, not {sorted(forms)}")
            for form, unit in said.items():
                value = unit.get("value", "")
                if not value.strip():
                    found.append(f"{key}: {language} is empty")
                # Arabic's words for zero, one and two hold no number
                # (also where "one" is an id of its own).
                number = language == "ar" and (
                    form in {"zero", "one", "two"} or key.endswith(".one")
                )
                spoken = [p for p in wanted if not (number and p == "%lld")]
                if sorted(PLACEHOLDER.findall(value)) not in (wanted, spoken):
                    found.append(
                        f"{key}: {language} {form} has {PLACEHOLDER.findall(value)}, not {wanted}"
                    )
    return found


def test_the_catalogs_are_all_here() -> None:
    assert set(CATALOGS) == set(TARGETS) | set(PLISTS.values())


@pytest.mark.parametrize("catalog", CATALOGS)
def test_every_catalog_has_every_language_with_the_same_placeholders(catalog: str) -> None:
    strings = entries(catalog)
    assert strings
    assert gaps(strings) == []


@pytest.mark.parametrize("catalog", CATALOGS)
def test_a_translation_nobody_read_says_so(catalog: str) -> None:
    """Xcode's own mark ("needs review"), the apps' MACHINE-TRANSLATED.md. A native
    speaker's pass takes a language off UNREVIEWED, and its strings become "translated"."""
    wrong = [
        f"{key}: {language}"
        for key, entry in entries(catalog).items()
        for language, localization in entry["localizations"].items()
        for unit in units(localization).values()
        if unit["state"] != ("needs_review" if language in UNREVIEWED else "translated")
    ]
    assert wrong == []


def test_a_word_in_the_file_twice_is_found() -> None:
    with pytest.raises(AssertionError, match="twice: ..a"):
        json.loads('{"strings": {"a": 1, "a": 2}}', object_pairs_hook=once)


def test_a_gap_is_found() -> None:
    def unit(value: str) -> dict:
        return {"stringUnit": {"state": "translated", "value": value}}

    def plural(**forms: str) -> dict:
        return {"variations": {"plural": {form: unit(value) for form, value in forms.items()}}}

    whole = {language: unit("%1$@ · %2$lld") for language in LANGUAGES}
    assert gaps({"a": {"localizations": whole}}) == []
    assert gaps({"a": {"localizations": {k: v for k, v in whole.items() if k != "sv"}}}) == [
        "a: no sv"
    ]
    assert (
        gaps({"a": {"localizations": {**whole, "fr": unit("x")}}})[0]
        == "a: fr is not a language of the apps"
    )
    assert len(gaps({"a": {"localizations": {**whole, "de": unit("%1$@")}}})) == 1
    assert gaps({"a": {"localizations": {**whole, "de": unit(" ")}}})[0] == "a: de is empty"
    counted = {
        "ar": plural(
            zero="لا شيء", one="نقطة", two="نقطتان", few="%lld", many="%lld", other="%lld"
        ),
        **{language: plural(one="%lld", other="%lld") for language in ("de", "en", "sv")},
    }
    assert gaps({"n": {"localizations": counted}}) == []
    assert (
        "sv has the forms ['other']"
        in gaps({"n": {"localizations": {**counted, "sv": plural(other="%lld")}}})[0]
    )


def test_the_project_names_the_same_languages() -> None:
    project = (APP / "Homeframe.xcodeproj/project.pbxproj").read_text(encoding="utf-8")
    regions = re.search(r"knownRegions = \(([^)]*)\)", project)
    assert regions
    assert {
        region.strip(' "\n\t') for region in regions.group(1).split(",") if region.strip()
    } == LANGUAGES | {"Base"}


@pytest.mark.parametrize("catalog", TARGETS)
def test_every_id_the_code_says_is_in_its_catalog(catalog: str) -> None:
    said = {
        key
        for folder in TARGETS[catalog]
        for file in (APP / folder).rglob("*.swift")
        for key in SAID.findall(file.read_text(encoding="utf-8"))
    }
    assert sorted(said - set(entries(catalog))) == []


def test_the_words_the_targets_share_are_in_one_of_their_catalogs() -> None:
    """Shared/ is compiled into the app, the widgets and the share sheet: the app's catalog
    holds all of it, and a word two of them hold is the same word."""
    app = entries("Homeframe/Localizable.xcstrings")
    said = {
        key
        for file in (APP / "Shared").rglob("*.swift")
        for key in SAID.findall(file.read_text(encoding="utf-8"))
    }
    assert sorted(said - set(app)) == []
    for other in ("HomeframeShare/Localizable.xcstrings", "HomeframeWidgets/Localizable.xcstrings"):
        differs = [
            key
            for key, entry in entries(other).items()
            if key in app and entry["localizations"] != app[key]["localizations"]
        ]
        assert differs == [], other


@pytest.mark.parametrize("plist", PLISTS)
def test_every_permission_text_is_translated_and_says_what_the_plist_says(plist: str) -> None:
    info = plistlib.loads((APP / plist).read_bytes())
    strings = entries(PLISTS[plist])
    for key, text in info.items():
        if key.endswith("UsageDescription"):
            assert strings[key]["localizations"]["en"]["stringUnit"]["value"] == text, key


@pytest.mark.parametrize("language", ["de", "sv"])
def test_every_siri_phrase_is_said_in_the_language(language: str) -> None:
    code = (APP / "Homeframe/Personal/FavoriteShortcuts.swift").read_text(encoding="utf-8")
    english = [
        phrase.replace(r"\(\.$favorite)", "${favorite}").replace(
            r"\(.applicationName)", "${applicationName}"
        )
        for phrase in re.findall(r'^\s+"([^"]*applicationName[^"]*)",$', code, re.M)
    ]
    assert len(english) == 7
    table = (APP / f"Homeframe/{language}.lproj/AppShortcuts.strings").read_text(encoding="utf-8")
    phrases = dict(re.findall(r'^"([^"]+)" = "([^"]+)";$', table, re.M))
    assert sorted(phrases) == sorted(english)
    for phrase, said in phrases.items():
        assert sorted(PLACEHOLDER.findall(said)) == sorted(PLACEHOLDER.findall(phrase)), said
        assert said != phrase
    assert len(set(phrases.values())) == len(phrases)
