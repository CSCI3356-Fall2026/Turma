"""analytics.charts and the {% load dashboard %} components: number formatting, axis ticks, trend
geometry, bar rows, and that each component renders (and escapes) what it's given."""

from collections import Counter
from datetime import date

from django.http import QueryDict
from django.template import Context, Template
from django.test import SimpleTestCase

from . import charts, periods
from .periods import change
from .stats import Breakdown, Part, Row, Trend, breakdown


class FormatTests(SimpleTestCase):
    def test_values(self):
        self.assertEqual(charts.fmt_value(1284), "1,284")
        self.assertEqual(charts.fmt_value(12_900), "12.9k")
        self.assertEqual(charts.fmt_value(1.75, "avg"), "1.8")
        self.assertEqual(charts.fmt_value(2.0, "avg"), "2")
        self.assertEqual(charts.fmt_value(56.4, "pct"), "56%")
        self.assertEqual(charts.fmt_value(None), "–")

    def test_deltas(self):
        self.assertEqual(charts.fmt_delta(change(12, 8)), "+4 (+50%)")
        self.assertEqual(charts.fmt_delta(change(6, 8)), "−2 (−25%)")
        self.assertEqual(charts.fmt_delta(change(3, 0)), "+3")  # no percentage from zero
        self.assertEqual(charts.fmt_delta(change(3, 3)), "No change")
        self.assertEqual(charts.fmt_delta(change(3, None)), "")
        self.assertEqual(charts.fmt_delta(change(1.5, 1.0), "avg"), "+0.5 (+50%)")
        self.assertEqual(charts.fmt_delta(change(60, 52), "pct"), "+8 pts")
        self.assertEqual(charts.fmt_delta(None), "")

    def test_tone(self):
        self.assertEqual(charts.tone(change(5, 3)), "good")
        self.assertEqual(charts.tone(change(5, 3), good="down"), "bad")  # e.g. more departures
        self.assertEqual(charts.tone(change(5, 3), good="none"), "flat")
        self.assertEqual(charts.tone(change(3, 3)), "flat")
        self.assertEqual(charts.tone(change(3, None)), "")

    def test_nice_ticks(self):
        self.assertEqual(charts.nice_ticks(0), [0, 1])
        self.assertEqual(charts.nice_ticks(3), [0, 1, 2, 3])
        self.assertEqual(charts.nice_ticks(7), [0, 2, 4, 6, 8])
        self.assertEqual(charts.nice_ticks(40), [0, 10, 20, 30, 40])
        self.assertEqual(charts.nice_ticks(41), [0, 20, 40, 60])
        self.assertEqual(charts.nice_ticks(1234), [0, 500, 1000, 1500])


class TrendChartTests(SimpleTestCase):
    def trend(self, values, prev=None):
        return Trend([f"Oct {i + 1}" for i in range(len(values))], values, prev, "day", "the previous 5 days")

    def test_geometry(self):
        c = charts.trend_chart(self.trend([0, 2, 4, 1, 3], [1, 1, 1, 1, 1]), what="RSVPs")
        self.assertEqual([p.x for p in c.points], [0, 25, 50, 75, 100])
        self.assertEqual(c.points[0].y, 100)  # zero sits on the baseline
        self.assertEqual(c.points[2].y, charts.TOP_PAD)  # the top tick is 4: the max touches it
        self.assertEqual([t for t, _ in c.ticks], ["0", "1", "2", "3", "4"])
        self.assertTrue(c.path.startswith("M0.00 100.00 L25.00"))
        self.assertTrue(c.area.endswith("L100.00 100 L0.00 100 Z"))
        self.assertTrue(c.prev_path)
        self.assertEqual(c.summary, "RSVPs: 10 from Oct 1 to Oct 5, compared with 5 over the previous 5 days.")
        self.assertEqual(c.col_width, 20)

    def test_x_labels_end_on_the_last_bucket(self):
        c = charts.trend_chart(self.trend(list(range(30))))
        self.assertLessEqual(len(c.x_labels), charts.MAX_X_LABELS + 1)
        self.assertEqual((c.x_labels[0].label, c.x_labels[-1].label), ("Oct 1", "Oct 30"))

    def test_columns_sit_in_the_middle_of_their_slots(self):
        c = charts.trend_chart(self.trend([0, 4, 2, 1]), shape="columns")
        self.assertEqual([p.x for p in c.points], [12.5, 37.5, 62.5, 87.5])
        self.assertEqual(c.points[1].height, 100 - charts.TOP_PAD)
        self.assertEqual(c.points[0].height, 0)
        self.assertEqual((c.path, c.area, c.shape, c.has_prev), ("", "", "columns", False))

    def test_stacked_columns(self):
        t = Trend(["Oct 1", "Oct 2"], [3, 1], [2, 2], "day", "the previous 2 days",
                  [Part("Personal", "s1", [1, 1]), Part("For a club", "s2", [2, 0])])
        c = charts.trend_chart(t, shape="columns")
        self.assertEqual(c.parts, [("s1", "Personal"), ("s2", "For a club")])
        self.assertEqual([(k, v) for k, _, v, _ in c.points[0].segments], [("s1", 1), ("s2", 2)])
        html = render('{% trend t what="Events" %}', t=t)
        self.assertIn('<i class="key bar s2"></i>For a club', html)
        self.assertIn('<i class="an-seg s1" style="flex:1"></i><i class="an-seg s2" style="flex:2"></i>', html)
        self.assertIn('data-parts="s1:Personal:1|s2:For a club:2"', html)
        self.assertIn('<th scope="col">Total</th>', html)
        self.assertIn("<td>Oct 2</td><td>1</td><td>0</td><td>1</td><td>2</td>", html)

    def test_single_bucket_and_nothing(self):
        c = charts.trend_chart(self.trend([3]))
        self.assertEqual(c.points[0].x, 50)
        self.assertEqual(c.area, "")
        self.assertEqual(c.prev_path, "")
        self.assertIsNone(charts.trend_chart(Trend([], [])))


class BarRowTests(SimpleTestCase):
    def test_widths_share_one_scale_with_the_comparison(self):
        b = breakdown(Counter({"Coding": 4, "AI": 2}), Counter({"Coding": 8, "AI": 2}), 5)
        rows = charts.bar_rows(b, share_of="events")
        self.assertEqual([(r.label, r.width, r.prev_x) for r in rows], [("Coding", 50, 100), ("AI", 25, 25)])
        self.assertEqual(rows[0].delta, "−4 (−50%)")
        self.assertEqual(rows[0].tone, "bad")
        self.assertEqual(rows[0].share_text, "80% of events")
        self.assertEqual(rows[1].delta, "No change")

    def test_no_comparison(self):
        rows = charts.bar_rows(Breakdown([Row("Coding", 3)], 3))
        self.assertEqual((rows[0].width, rows[0].prev_x, rows[0].delta), (100, None, ""))


def render(source: str, **ctx) -> str:
    return Template("{% load dashboard %}" + source).render(Context(ctx))


class ComponentTests(SimpleTestCase):
    def test_stat(self):
        html = render('{% stat "Events" c hint="RSVPs to events that started" %}', c=change(5, 4))
        self.assertIn('<div class="an-stat-value">5</div>', html)
        self.assertIn('class="an-delta good"', html)
        self.assertIn("+1 (+25%)", html)
        self.assertIn("was 4", html)
        self.assertIn("RSVPs to events that started", html)
        self.assertNotIn("an-delta", render('{% stat "Events" c %}', c=change(0, 0)))  # nothing to say
        html = render('{% stat "Average" None kind="avg" %}')
        self.assertIn('<div class="an-stat-value">–</div>', html)
        self.assertNotIn("an-delta", html)

    def test_bars_escape_hidden_and_empty(self):
        b = Breakdown([Row("<b>Club</b>", 3, 1, note="your club", highlight=True)], 3)
        html = render('{% bars b share_of="events" %}', b=b)
        self.assertIn("&lt;b&gt;Club&lt;/b&gt;", html)
        self.assertIn('class="an-bar hl"', html)
        self.assertIn('style="width:100.00%"', html)
        self.assertIn("an-tick", html)
        self.assertIn("Before", html)  # legend for the tick
        self.assertIn("+2 (+200%) (was 1)", html)
        self.assertIn("Fewer than 3", render('{% bars None hidden="Fewer than 3 members share this." %}'))
        self.assertIn("No events yet.", render('{% bars b empty="No events yet." %}', b=Breakdown()))

    def test_trend(self):
        t = Trend(["Oct 1", "Oct 2"], [1, 3], [2, 0], "day", "the previous 2 days")
        html = render('{% trend t what="RSVPs" shape="line" %}', t=t)
        self.assertIn("data-trend", html)
        self.assertIn('class="an-line prev"', html)
        self.assertNotIn("an-cols", html)
        self.assertIn("The previous 2 days", html)  # legend and table heading
        self.assertIn('data-label="Oct 2" data-v="3" data-p="0"', html)
        self.assertIn("<td>Oct 1</td><td>1</td><td>2</td>", html)
        self.assertNotIn("an-line prev", render('{% trend t shape="line" %}', t=Trend(["Oct 1"], [1])))
        cols = render('{% trend t what="RSVPs" %}', t=t)  # columns by default
        self.assertIn('class="an-cols paired"', cols)
        self.assertIn('<i class="an-col prev zero" style="height:0.00%"></i><i class="an-col" style="height:', cols)
        self.assertNotIn("<svg", cols)
        self.assertIn("<td>Oct 1</td><td>1</td><td>2</td>", cols)
        self.assertEqual(render("{% trend None %}").strip(), "")

    def test_range_form(self):
        sel = periods.parse_range(QueryDict("range=90d&compare=year"), today=date(2025, 10, 17))
        html = render('{% range_form sel keep=keep today=today %}', sel=sel, keep={"tab": "hosting"},
                      today=date(2025, 10, 17))
        self.assertIn('<option value="90d" selected>', html)
        self.assertIn('<option value="year" selected>', html)
        self.assertIn('<input type="hidden" name="tab" value="hosting">', html)
        self.assertIn('class="an-custom" hidden', html)
        self.assertIn('max="2025-10-17"', html)
        self.assertIn("Jul 20 – Oct 17, 2025 · compared with Jul 20 – Oct 17, 2024", html)
        self.assertIn('<option value="custom" hidden disabled>Custom dates</option>', html)
        self.assertIn('class="an-custom-compare" hidden', html)

    def test_range_form_custom_comparison(self):
        sel = periods.parse_range(QueryDict("range=custom&from=2025-09-01&to=2025-09-30&compare=custom"
                                            "&cfrom=2025-03-01&cto=2025-03-30"), today=date(2025, 10, 17))
        html = render('{% range_form sel %}', sel=sel)
        self.assertIn('<option value="custom" selected>Custom dates</option>', html)
        self.assertIn('name="cfrom" value="2025-03-01"', html)
        self.assertNotIn('class="an-custom-compare" hidden', html)
        self.assertIn("compared with Mar 1 – Mar 30, 2025", html)

    def test_range_form_keeps_a_bad_custom_range_open_for_fixing(self):
        sel = periods.parse_range(QueryDict("range=custom&from=2025-10-05&to=2025-10-01"), today=date(2025, 10, 17))
        html = render("{% range_form sel %}", sel=sel)
        self.assertIn('<option value="custom" selected>', html)
        self.assertNotIn('class="an-custom" hidden', html)
        self.assertIn('value="2025-10-05"', html)
        self.assertIn("Showing the past 30 days instead.", html)
        all_time = periods.parse_range(QueryDict("range=all"), today=date(2025, 10, 17))
        self.assertIn('name="compare" disabled', render("{% range_form sel %}", sel=all_time))
