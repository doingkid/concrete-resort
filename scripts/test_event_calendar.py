"""Exercise both languages through the real page renderers; no network or fixtures in production data."""
import re
import unittest
from datetime import date, datetime, timezone
from unittest.mock import patch
import generate as g


class CalendarTest(unittest.TestCase):
    def test_third_sunday(self):
        cases = {"2026-12-19": "2026-12-20", "2026-12-20": "2026-12-20",
                 "2026-12-21": "2027-01-17", "2026-12-22": "2027-01-17",
                 "2027-01-17": "2027-01-17", "2027-01-18": "2027-02-21",
                 "2027-02-21": "2027-02-21", "2027-02-22": "2027-03-21",
                 "2028-02-29": "2028-03-19"}
        for now, expected in cases.items():
            with self.subTest(now=now):
                self.assertEqual(g.next_regular_date(date.fromisoformat(now)).isoformat(), expected)

    def test_midnight_japan(self):
        for hour, minute, day in [(14, 59, 20), (15, 0, 21)]:
            instant = datetime(2026, 12, 20, hour, minute, tzinfo=timezone.utc)
            self.assertEqual(g.jst_date(instant), date(2026, 12, day))

    @staticmethod
    def section(html):
        return html.split('class="next-slot"', 1)[1].split("</section>", 1)[0]

    def test_confirmed_on_day_and_future_precedence(self):
        # Use an isolated historical snapshot; future announcements must not break this regression.
        dec = next(e for e in g.events if e["date"] == "2026-12-20")
        newer = dict(dec, date="2027-01-24")
        for today, e in [(date(2026, 12, 19), dec), (date(2026, 12, 20), dec),
                         (date(2026, 12, 22), newer), (date(2027, 1, 24), newer)]:
            with patch.object(g, "TODAY", today), patch.object(g, "events", [newer, dec]):
                for lang in ("ja", "en"):
                    slot = self.section(g.home_page(lang))
                    self.assertIn(g.issue_path(e, lang), slot)
                    self.assertNotIn("tentative", slot)
                    self.assertNotIn("予定", slot)
                    self.assertIn(g.issue_path(e, lang), g.events_index(lang))

    def test_tentative_not_a_confirmed_event(self):
        dec = next(e for e in g.events if e["date"] == "2026-12-20")
        for day, next_date in [("2026-12-22", "2027-01-17"), ("2027-01-18", "2027-02-21")]:
            with patch.object(g, "TODAY", date.fromisoformat(day)), patch.object(g, "events", [dec]):
                for lang, marker in [("ja", "予定"), ("en", "tentative")]:
                    for html in (g.home_page(lang), g.events_index(lang)):
                        slot = self.section(html)
                        self.assertIn(next_date, slot)
                        self.assertIn(marker, slot)
                        self.assertNotIn("15:00", slot)
                        self.assertNotIn("12-20", slot)
                        self.assertNotIn("/events/" + next_date + "/", html)
                        self.assertIn(g.issue_path(dec, lang), html)
                        for script in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
                            self.assertNotIn(next_date, script)

if __name__ == "__main__":
    unittest.main()
