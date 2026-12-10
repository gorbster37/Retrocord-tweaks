import unittest
from datetime import datetime, timezone
from unittest import mock

from services.achievement import Achievement
from services.progress import Result


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


class FormatDisplayDatetimeTests(unittest.TestCase):
    def format(self, moment, timezone_name="America/New_York"):
        from utils.formatting import format_display_datetime

        return format_display_datetime(moment, timezone_name)

    def test_single_digit_day_and_hour_have_no_leading_zero(self):
        # 14:07 UTC in March is 9:07 AM Eastern Standard Time.
        self.assertEqual(self.format(utc(2026, 3, 5, 14, 7, 59)), "Mar 5, 2026 · 9:07 AM")

    def test_noon_is_12_pm(self):
        # July is daylight saving time: UTC-4.
        self.assertEqual(self.format(utc(2026, 7, 4, 16, 0)), "Jul 4, 2026 · 12:00 PM")

    def test_midnight_is_12_am(self):
        self.assertEqual(self.format(utc(2026, 1, 1, 5, 0)), "Jan 1, 2026 · 12:00 AM")

    def test_conversion_back_across_a_date_boundary(self):
        # 03:59 UTC on Dec 10 is still Dec 9 in New York.
        self.assertEqual(self.format(utc(2026, 12, 10, 3, 59, 2)), "Dec 9, 2026 · 10:59 PM")

    def test_conversion_forward_across_a_date_boundary(self):
        self.assertEqual(self.format(utc(2026, 12, 9, 20, 30), "Asia/Tokyo"), "Dec 10, 2026 · 5:30 AM")

    def test_naive_times_are_treated_as_utc(self):
        self.assertEqual(self.format(datetime(2026, 12, 10, 3, 59, 2)), "Dec 9, 2026 · 10:59 PM")


class FooterDateTests(unittest.TestCase):
    """The embed footers use the shared format, in the display timezone."""

    def test_achievement_footer_date(self):
        achievement = Achievement({"Date": "2026-12-10 03:59:02"})
        self.assertEqual(achievement.date_local, "Dec 9, 2026 · 10:59 PM")

    def test_achievement_without_date(self):
        self.assertEqual(Achievement({}).date_local, "N/A")

    def test_mastery_footer_date(self):
        result = Result({"HighestAwardDate": "2026-12-10T03:59:02+00:00"})
        self.assertEqual(result.highest_award_date_format, "Dec 9, 2026 · 10:59 PM")

    def test_mastery_without_date(self):
        self.assertIsNone(Result({}).highest_award_date_format)


class DisplayTimezoneSettingTests(unittest.TestCase):
    def resolve(self, settings):
        from utils import formatting

        with mock.patch.object(formatting, "optional_setting", lambda name, default: settings.get(name, default)):
            return formatting.display_timezone_setting()

    def test_display_timezone_wins(self):
        settings = {"DISPLAY_TIMEZONE": "Europe/Amsterdam", "DAILY_OVERVIEW_TIMEZONE": "America/Chicago"}
        self.assertEqual(self.resolve(settings), "Europe/Amsterdam")

    def test_falls_back_to_daily_overview_timezone(self):
        self.assertEqual(self.resolve({"DAILY_OVERVIEW_TIMEZONE": "America/Chicago"}), "America/Chicago")

    def test_defaults_to_new_york(self):
        self.assertEqual(self.resolve({}), "America/New_York")


if __name__ == "__main__":
    unittest.main()
