"""What the demo capture (tools/demo/capture.py) waits for before it closes a screen."""

import unittest

from tools.demo.capture import Recorder


class FakePage:
    """Its clock is `wait_for_timeout`; `answers` arrive at their moment (ms)."""

    def __init__(self, rec: Recorder, answers: dict[int, str]) -> None:
        self.rec, self.answers, self.now = rec, answers, 0

    def wait_for_timeout(self, ms: float) -> None:
        self.now += ms
        for at in [at for at in self.answers if at <= self.now]:
            self.rec.store(self.answers.pop(at), 200, {"days": []})


class WaitForRead(unittest.TestCase):
    def test_waits_for_a_read_a_page_built_ahead_holds_back(self):
        rec = Recorder()
        page = FakePage(rec, {12_000: "http://x/api/mealie/mealplan?start=2026-12-01&days=7"})
        self.assertTrue(rec.wait_for_read(page, "/api/mealie/mealplan?days=7", 60))
        self.assertEqual(page.now, 12_000)

    def test_another_question_to_the_same_address_is_not_the_read(self):
        rec = Recorder()
        page = FakePage(rec, {0: "http://x/api/mealie/mealplan?start=2026-12-01&days=14"})
        self.assertFalse(rec.wait_for_read(page, "/api/mealie/mealplan?days=7", 3))

    def test_a_batch_the_browser_kept_no_copy_of_is_asked_again(self):
        class Gone:
            url = "http://x/api/batch?p=%2Fapi%2Fmealie%2Fmealplan%3Fstart%3D2026-12-01%26days%3D7&p=%2Fapi%2Falarms"

            def text(self):
                raise RuntimeError("No data found for resource with given identifier")

        rec = Recorder()
        rec.store("http://x/api/alarms", 200, [])
        rec._batch(Gone())
        self.assertTrue(rec.wait_for_read(FakePage(rec, {}), "/api/mealie/mealplan?days=7", 0))
        asked: list[str] = []
        rec.get = lambda page, path: asked.append(path)
        rec.ask_lost(None)
        self.assertEqual(asked, ["/api/mealie/mealplan?start=2026-12-01&days=7"])
        self.assertEqual(rec.lost, [])


if __name__ == "__main__":
    unittest.main()
