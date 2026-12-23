"""The apps' demo house ("Try a demo house", docs/DEMO.md "In the apps") is in every
build a store sees (#299): the release workflow makes it before each Gradle build, and
both Android modules refuse a play or release build without it unless told
HF_DEMO_OPTIONAL=YES, as the iOS app's build does."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def _jobs(text: str) -> list[str]:
    """The release workflow's jobs, each as its text."""
    body = text.split("\njobs:\n", 1)[1]
    return re.split(r"\n  (?=[A-Za-z0-9_-]+:\n)", body)


class DemoAssetsTest(unittest.TestCase):
    def test_the_release_workflow_makes_the_demo_before_every_android_build(self) -> None:
        text = (REPO / ".github/workflows/release.yml").read_text()
        built = 0
        for job in _jobs(text):
            gradle = [m.start() for m in re.finditer(r"gradle --no-daemon[^\n]*(bundle|assemble)", job)]
            if not gradle:
                continue
            built += 1
            demo = job.find("tv-app/scripts/demo-assets.sh all")
            self.assertNotEqual(demo, -1, job.splitlines()[0])
            self.assertLess(demo, gradle[0], job.splitlines()[0])
        self.assertGreaterEqual(built, 2)  # the signed APKs and the store bundles

    def test_every_play_and_release_build_needs_the_demo(self) -> None:
        for module in ("app", "tablet"):
            text = (REPO / f"tv-app/{module}/build.gradle.kts").read_text()
            found = re.search(r'val demoRequired = Regex\("(.+?)"\)', text)
            self.assertIsNotNone(found, module)
            required = re.compile(found.group(1))
            for task in ("mergePlayReleaseAssets", "mergePlayDebugAssets", "mergePlayQaAssets",
                         "mergeDirectReleaseAssets", "mergeAmazonReleaseAssets", "mergeAmazonQaAssets"):
                self.assertTrue(required.fullmatch(task), f"{module}: {task}")
            for task in ("mergeDirectDebugAssets", "mergeAmazonDebugAssets"):
                self.assertFalse(required.fullmatch(task), f"{module}: {task}")
            self.assertIn('System.getenv("HF_DEMO_OPTIONAL") != "YES"', text, module)


if __name__ == "__main__":
    unittest.main()
