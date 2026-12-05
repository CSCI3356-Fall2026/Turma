"""analytics.periods: presets, custom ranges, comparisons, buckets and change math."""

from datetime import date, datetime, timedelta, timezone

from django.http import QueryDict
from django.test import SimpleTestCase

from core.clock import ET
from core.fmt import today

from . import periods as p

TODAY = date(2025, 10, 17)  # the demo clock's day (a Friday)


def sel(query: str = "", **kw):
    return p.parse_range(QueryDict(query), today=kw.pop("today", TODAY), **kw)


class PresetTests(SimpleTestCase):
    def test_default_is_the_past_30_days_ending_today(self):
        s = sel()
        self.assertEqual((s.preset, s.period.first, s.period.last), ("30d", date(2025, 9, 18), TODAY))
        self.assertEqual(s.period.days, 30)
        self.assertEqual(s.period.label, "Past 30 days")
        self.assertEqual(s.error, "")

    def test_uses_the_app_clock_by_default(self):
        self.assertEqual(p.parse_range({}).period.last, today())

    def test_presets(self):
        self.assertEqual(sel("range=90d").period.first, date(2025, 7, 20))
        twelve = sel("range=12m").period
        self.assertEqual((twelve.first, twelve.last), (date(2024, 10, 18), TODAY))
        sem = sel("range=semester").period
        self.assertEqual((sem.first, sem.label), (date(2025, 8, 15), "Fall 2025 so far"))
        self.assertEqual(sel("range=semester", today=date(2026, 3, 2)).period.first, date(2026, 1, 1))
        self.assertEqual(sel("range=semester", today=date(2026, 7, 1)).period.label, "Summer 2026 so far")

    def test_all_time_starts_at_earliest_and_never_compares(self):
        s = sel("range=all&compare=prev", earliest=date(2025, 9, 1))
        self.assertEqual((s.period.first, s.period.last), (date(2025, 9, 1), TODAY))
        self.assertIsNone(s.compare)
        self.assertEqual(s.compare_mode, "none")
        self.assertEqual(s.compare_phrase, "")
        self.assertEqual(sel("range=all").period.first, TODAY - timedelta(days=p.ALL_TIME_FALLBACK_DAYS))

    def test_unknown_values_fall_back(self):
        s = sel("range=forever&compare=sideways")
        self.assertEqual((s.preset, s.compare_mode), ("30d", "prev"))


class CustomRangeTests(SimpleTestCase):
    def test_valid_range_is_inclusive_and_echoed(self):
        s = sel("range=custom&from=2025-09-01&to=2025-09-30")
        self.assertEqual((s.period.first, s.period.last, s.period.days), (date(2025, 9, 1), date(2025, 9, 30), 30))
        self.assertEqual(s.period.label, "Sep 1 – Sep 30, 2025")
        self.assertEqual(s.params, {"range": "custom", "compare": "prev", "from": "2025-09-01", "to": "2025-09-30"})
        self.assertEqual((s.custom_from, s.custom_to), ("2025-09-01", "2025-09-30"))

    def test_end_after_today_is_cut_to_today(self):
        self.assertEqual(sel("range=custom&from=2025-10-01&to=2025-12-31").period.last, TODAY)

    def test_bad_ranges_fall_back_to_the_default_with_a_message(self):
        cases = {
            "range=custom&from=2025-09-01": "Pick both",
            "range=custom&from=nope&to=2025-09-01": "Pick both",
            "range=custom&from=2025-10-01&to=2025-09-01": "before the end date",
            "range=custom&from=2025-11-01&to=2025-12-01": "already started",
            "range=custom&from=2020-01-01&to=2025-10-01": "up to 3 years",
        }
        for query, message in cases.items():
            with self.subTest(query):
                s = sel(query)
                self.assertIn(message, s.error)
                self.assertEqual(s.preset, "30d")
                self.assertEqual(s.period.days, 30)
        s = sel("range=custom&from=2025-10-01&to=2025-09-01")
        self.assertEqual((s.custom_from, s.custom_to), ("2025-10-01", "2025-09-01"))  # kept for fixing


class ComparisonTests(SimpleTestCase):
    def test_previous_period_is_the_same_length_right_before(self):
        s = sel()
        self.assertEqual((s.compare.first, s.compare.last), (date(2025, 8, 19), date(2025, 9, 17)))
        self.assertEqual(s.compare.days, s.period.days)
        self.assertEqual(s.compare_phrase, "vs. the previous 30 days")

    def test_same_dates_last_year(self):
        s = sel("range=custom&from=2025-09-01&to=2025-09-30&compare=year")
        self.assertEqual((s.compare.first, s.compare.last), (date(2024, 9, 1), date(2024, 9, 30)))
        self.assertEqual(s.compare_phrase, "vs. the same dates last year")
        self.assertEqual(p.year_earlier(date(2024, 2, 29)), date(2023, 2, 28))

    def test_semester_compares_with_last_year_by_default(self):
        s = sel("range=semester")
        self.assertEqual(s.compare_mode, "year")
        self.assertEqual(s.compare.first, date(2024, 8, 15))
        self.assertEqual(sel("range=semester&compare=none").compare, None)

    def test_change(self):
        self.assertEqual(p.change(12, 8).pct, 50)
        self.assertEqual(p.change(12, 8).direction, "up")
        self.assertEqual(p.change(4, 8).direction, "down")
        self.assertEqual(p.change(4, 4).direction, "flat")
        self.assertIsNone(p.change(3, 0).pct)  # no percentage from zero...
        self.assertEqual(p.change(3, 0).direction, "up")  # ...but still a rise
        self.assertEqual(p.change(3, None).direction, "")


class PeriodTimeTests(SimpleTestCase):
    def test_start_and_end_are_et_midnights_end_exclusive(self):
        period = p.Period(date(2025, 11, 1), date(2025, 11, 2))  # US DST ends Nov 2
        self.assertEqual(period.start, datetime(2025, 11, 1, tzinfo=ET))
        self.assertEqual(period.end, datetime(2025, 11, 3, tzinfo=ET))
        self.assertTrue(period.contains(datetime(2025, 11, 2, 23, 59, tzinfo=ET)))
        self.assertFalse(period.contains(datetime(2025, 11, 3, tzinfo=ET)))
        # Stored times are UTC: 3:30am UTC on Nov 3 is 10:30pm ET on Nov 2, so it's inside.
        self.assertTrue(period.contains(datetime(2025, 11, 3, 3, 30, tzinfo=timezone.utc)))

    def test_range_text(self):
        self.assertEqual(p.range_text(date(2025, 10, 3), date(2025, 10, 3)), "Oct 3, 2025")
        self.assertEqual(p.range_text(date(2024, 12, 1), date(2025, 1, 5)), "Dec 1, 2024 – Jan 5, 2025")


class BucketTests(SimpleTestCase):
    def test_granularity_follows_length(self):
        def unit(days):
            return p.granularity(p.Period(TODAY - timedelta(days=days - 1), TODAY))

        self.assertEqual([unit(1), unit(45), unit(46), unit(183), unit(184)], ["day", "day", "week", "week", "month"])

    def test_daily(self):
        b = p.buckets(sel().period)
        self.assertEqual(len(b), 30)
        self.assertEqual((b[0].label, b[-1].label), ("Sep 18", "Oct 17"))

    def test_weekly_buckets_run_monday_to_sunday_clipped_to_the_period(self):
        b = p.buckets(sel("range=90d").period)  # Sun Jul 20 .. Fri Oct 17
        self.assertEqual((b[0].first, b[0].last), (date(2025, 7, 20), date(2025, 7, 20)))
        self.assertEqual((b[1].first, b[1].last), (date(2025, 7, 21), date(2025, 7, 27)))
        self.assertEqual((b[-1].first, b[-1].last), (date(2025, 10, 13), TODAY))
        self.assertEqual(sum((x.last - x.first).days + 1 for x in b), 90)

    def test_monthly(self):
        b = p.buckets(sel("range=12m").period)
        self.assertEqual(len(b), 13)  # Oct 18, 2024 .. Oct 17, 2025 touches 13 months
        self.assertEqual((b[0].label, b[0].first, b[0].last), ("Oct 2024", date(2024, 10, 18), date(2024, 10, 31)))
        self.assertEqual((b[2].first, b[2].last), (date(2024, 12, 1), date(2024, 12, 31)))
        self.assertEqual(b[3].first, date(2025, 1, 1))

    def test_counting_uses_et_days(self):
        b = p.buckets(p.Period(date(2025, 10, 1), date(2025, 10, 3)))
        late = datetime(2025, 10, 2, 23, 30, tzinfo=ET)  # 3:30am UTC on Oct 3, still Oct 2 here
        moments = [late, datetime(2025, 10, 1, 9, tzinfo=ET), datetime(2025, 10, 5, tzinfo=ET)]
        self.assertEqual(p.count_by_bucket(b, moments), [1, 1, 0])
        self.assertIsNone(p.bucket_index(b, date(2025, 9, 30)))
        self.assertEqual(p.bucket_index(b, date(2025, 10, 3)), 2)
        self.assertEqual(p.count_by_bucket([], moments), [])

    def test_comparison_buckets_line_up(self):
        s = sel("range=90d")
        cur = p.buckets(s.period)
        prev = p.aligned_buckets(cur, s.compare, s.compare_mode)
        self.assertEqual(len(prev), len(cur))
        self.assertEqual(prev[0].first, s.compare.first)
        self.assertEqual(prev[-1].last, s.compare.last)
        y = sel("range=12m&compare=year")
        cur = p.buckets(y.period)
        prev = p.aligned_buckets(cur, y.compare, "year")
        self.assertEqual((prev[2].first, prev[2].last), (date(2023, 12, 1), date(2023, 12, 31)))
        self.assertEqual(prev[-1].last, y.compare.last)
