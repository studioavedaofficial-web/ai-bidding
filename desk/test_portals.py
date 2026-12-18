from datetime import timedelta
from unittest.mock import patch

import httpx
from django.test import SimpleTestCase, TestCase
from django.utils.timezone import now
from lxml import html

from .management.commands.sync_portals import claim, configure, refresh
from .models import PortalRun, Source, Tender
from .portals import PublicReader, link, parse

SAMPLES = {
    "FED": """<tr class="cb-rt-main"><td/><td/><td><strong>TEST1</strong></td><td><strong>Fixture</strong></td>
    <td>Published</td><td>Dec 16, 2026</td><td><strong>Dec 30, 2026</strong><small>11:00 AM</small></td>
    <td><a href="/public/tenders/tender-details/TEST1"></a></td></tr><!-- hidden row -->
    <tr><td><strong>Sample Buyer</strong><small>Test - Pakistan</small></td></tr>""",
    "KP": """<tr><td>123</td><td>Fixture</td><td>Buyer</td><td>12-Dec-2026</td><td>19-Dec-2026</td><td><a href="sample.pdf"></a></td><td></td><td></td></tr>""",
    "PB": """<tr class="rgRow" id="example"><td>Notice</td><td>Fixture</td><td>Goods</td><td>11 Dec 2026</td><td>20 Dec 2026</td><td>Buyer</td><td></td><td><a href="Tenders/test.pdf"></a></td><td></td></tr>""",
    "BA": """<tr class="tender-row-main"><td>1</td><td><a class="td-title-link"><b>TSE-1</b><br>Fixture</a></td><td>Sample Buyer<br><b>District:</b> Test</td><td>Works</td><td>Rs. 1,050 Approved</td></tr>
    <tr><td>Dates</td></tr><tr><td><b>Publish:</b><span>12-Dec-2026</span><b>Dead Line:</b><span>23-Dec-2026 2:00 PM</span></td></tr>""",
}


def sample(code):
    return parse(code, html.fromstring("<table>" + SAMPLES[code] + "</table>"))


class PublicPages(SimpleTestCase):
    def test_four_formats(self):
        for code in SAMPLES:
            rows, bad = sample(code)
            self.assertEqual((len(rows), bad), (1, 0))
            self.assertEqual(rows[0]["title"], "Fixture")
            self.assertTrue(rows[0]["reference"].startswith(code + "-"))
        self.assertEqual(sample("BA")[0][0]["value"], 1050)
        self.assertEqual(sample("FED")[0][0]["closing_time"].hour, 11)
        self.assertEqual(sample("BA")[0][0]["closing_time"].hour, 14)
        self.assertEqual(
            sample("KP")[0][0]["source"], "https://kppra.gov.pk/sample.pdf"
        )

    def test_invalid_page(self):
        with self.assertRaises(ValueError):
            parse("KP", html.fromstring("<h1>Maintenance</h1>"))

    def test_external_links(self):
        for url in [
            "//other.invalid/foo",
            "javascript:alert(1)",
            "http://kppra.gov.pk",
        ]:
            self.assertEqual(link("KP", url), "https://kppra.gov.pk/activetenders")

    def test_robots(self):
        def serve(req):
            self.assertEqual(req.url.path, "/robots.txt")
            return httpx.Response(200, text="User-agent: *\nDisallow: /activetenders")

        with httpx.Client(transport=httpx.MockTransport(serve)) as client:
            with self.assertRaises(PermissionError):
                list(PublicReader("KP", client).pages())

    def test_kp_pagination(self):
        reader = PublicReader("KP", None)
        first = html.fromstring(
            "<html><a href='activetenders.php/?&amp;p=2'>2</a><a href='activetenders.php/?&amp;p=3'>3</a><table>"
            + SAMPLES["KP"]
            + "</table></html>"
        )
        other = html.fromstring("<html><table>" + SAMPLES["KP"] + "</table></html>")
        with (
            patch.object(reader, "policy"),
            patch.object(reader, "document", side_effect=[first, other, other]),
        ):
            self.assertEqual(len(list(reader.pages())), 3)

    def test_punjab_pagination(self):
        reader = PublicReader("PB", None)
        first = html.fromstring(
            """<form><div><a class="rgCurrentPage">1</a><a href="javascript:__doPostBack('ctl01','')">...</a></div><table>"""
            + SAMPLES["PB"]
            + "</table></form>"
        )
        other = html.fromstring(
            '<form><a class="rgCurrentPage">2</a><table>'
            + SAMPLES["PB"]
            + "</table></form>"
        )
        with (
            patch.object(reader, "policy"),
            patch.object(reader, "punjab_search", return_value=first),
            patch.object(reader, "document", side_effect=[first, other]),
        ):
            self.assertEqual(len(list(reader.pages())), 2)


class ScheduledSync(TestCase):
    def setUp(self):
        configure()
        self.source = Source.objects.get(portal="KP")

    def test_interval_and_configuration(self):
        configure()
        self.assertEqual(Source.objects.count(), 7)
        self.assertTrue(claim(self.source.pk))
        self.assertIsNone(claim(self.source.pk))
        Source.objects.filter(pk=self.source.pk).update(
            checked=now() - timedelta(minutes=14, seconds=59)
        )
        self.assertIsNone(claim(self.source.pk))
        Source.objects.filter(pk=self.source.pk).update(
            checked=now() - timedelta(minutes=15)
        )
        self.assertTrue(claim(self.source.pk))
        self.assertEqual(PortalRun.objects.count(), 2)

    @patch.object(PublicReader, "pages")
    def test_idempotence_amendment_and_outage(self, read):
        pk = self.source.pk
        data = sample("KP")
        read.return_value = [data]
        for i in range(3):
            if i == 2:
                data[0][0]["deadline"] += timedelta(days=1)
            Source.objects.filter(pk=pk).update(checked=None)
            refresh(pk)
            self.assertEqual(Tender.objects.get().revision, 1 if i < 2 else 2)
        self.source.refresh_from_db()
        last = self.source.success
        Source.objects.filter(pk=pk).update(checked=None)
        read.side_effect = ValueError("changed markup")
        refresh(pk)
        self.source.refresh_from_db()
        self.assertEqual(self.source.success, last)
        self.assertFalse(Tender.objects.get().cancelled)
        self.assertEqual(self.source.error, "changed markup")

    @patch.object(PublicReader, "pages")
    def test_retry_after(self, read):
        read.side_effect = httpx.HTTPStatusError(
            "slow down",
            request=httpx.Request("GET", "https://example.org"),
            response=httpx.Response(429, headers={"Retry-After": "3600"}),
        )
        refresh(self.source.pk)
        self.source.refresh_from_db()
        assert self.source.retry_after is not None
        self.assertGreater(self.source.retry_after, now() + timedelta(minutes=59))
        Source.objects.filter(pk=self.source.pk).update(checked=None)
        self.assertIsNone(claim(self.source.pk))


class ExtendedSources(SimpleTestCase):
    def test_an_opening_time_is_not_a_deadline(self):
        fixture = SAMPLES["BA"].replace("Dead Line:", "Opening Date:")
        with self.assertRaises(ValueError):
            parse("BA", html.fromstring("<table>" + fixture + "</table>"))

    def test_archive_rejects_active_rows(self):
        from .portals import sindh_archive

        row = html.fromstring("""<tr><td class="column-Serial">10</td>
        <td class="column-advertise_date">2019-01-01 00:00:00</td>
        <td class="column-close_date">2019-01-10 23:59:59</td>
        <td class="column-tender_title">Example</td><td class="column-organization_name">Sample</td>
        <td><a href="https://other.invalid">External link</a></td></tr>""")
        result = sindh_archive(row)
        self.assertEqual(result["source"], "http://e.pprasindh.gov.pk/tenderlst")
        self.assertEqual(result["province"], "Sindh")
        row.xpath("./td")[2].text = "2099-01-01 00:00:00"
        with self.assertRaises(ValueError):
            sindh_archive(row)

    def grid(self, refs, large=False):
        from unittest.mock import MagicMock

        from .balochistan import read_grid

        page = MagicMock()
        page.url = "https://bpptwo.vdc.services:5451/Tenders"
        page.goto.return_value.status = 200
        outputs = []
        for ref in refs:
            handle = MagicMock()
            handle.json_value.return_value = {
                "pages": len(refs),
                "total": len(refs) * 10,
                "table": "<table>" + SAMPLES["BA"].replace("TSE-1", ref) + "</table>",
            }
            outputs.append(handle)
        if large:
            first = MagicMock()
            first.json_value.return_value = {"total": 384, "pages": 39}
            outputs.insert(0, first)
        page.wait_for_function.side_effect = outputs
        return read_grid(page, 2)

    def test_all_active_windows(self):
        batches = list(self.grid(["A", "B", "C", "D"]))
        self.assertEqual(
            [r[0]["reference"] for r, bad in batches], ["BA-A", "BA-B", "BA-C", "BA-D"]
        )

    def test_hundred_row_windows(self):
        batches = list(self.grid(["B", "A", "C", "D"], large=True))
        self.assertEqual(
            [r[0]["reference"] for r, _ in batches], ["BA-B", "BA-A", "BA-C", "BA-D"]
        )

    def test_repeat_window_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "same page"):
            list(self.grid(["A", "A"]))

    def test_browser_failure_keeps_first_page(self):
        reader = PublicReader("BA", None)
        doc = html.fromstring("<table>" + SAMPLES["BA"] + "</table>")
        with (
            patch.object(reader, "policy"),
            patch.object(reader.rules, "can_fetch", return_value=True),
            patch.object(reader, "document", return_value=doc),
            patch(
                "desk.balochistan.interactive_pages", side_effect=ValueError("offline")
            ),
        ):
            pages = reader.pages()
            self.assertEqual(next(pages)[0][0]["reference"], "BA-TSE-1")
            with self.assertRaisesRegex(ValueError, "offline"):
                next(pages)


class PunjabRecovery(TestCase):
    def setUp(self):
        configure()
        self.source = Source.objects.get(portal="PB")

    @patch("desk.portals.time.sleep")
    def test_search_retries_only_failed_request(self, sleep):
        methods = []

        def serve(request):
            methods.append(request.method)
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            if request.method == "GET":
                return httpx.Response(
                    200, text='<form><input name="submit" value="Search"></form>'
                )
            if len(methods) == 3:
                return httpx.Response(503)
            if len(methods) == 4:
                raise httpx.ReadTimeout("timeout", request=request)
            return httpx.Response(200, text="<table>" + SAMPLES["PB"] + "</table>")

        with httpx.Client(transport=httpx.MockTransport(serve)) as client:
            batches = list(PublicReader("PB", client).pages())
        self.assertEqual(methods, ["GET", "GET", "POST", "POST", "POST"])
        self.assertEqual(len(batches), 1)
        self.assertEqual(
            [x.args[0] for x in sleep.call_args_list if x.args[0] >= 5], [5, 10]
        )

    @patch("desk.portals.time.sleep")
    def test_exhaustion_keeps_normal_interval(self, sleep):
        with patch.object(
            PublicReader,
            "_read_once",
            side_effect=httpx.HTTPStatusError(
                "unavailable",
                request=httpx.Request("GET", "https://example.org"),
                response=httpx.Response(503),
            ),
        ) as read:
            refresh(self.source.pk)
        self.source.refresh_from_db()
        self.assertEqual(read.call_count, 3)
        self.assertEqual(self.source.error, "HTTP 503 · robots.txt")
        self.assertIsNone(self.source.retry_after)
        assert self.source.checked is not None
        self.assertEqual(
            self.source.next_due, self.source.checked + timedelta(minutes=15)
        )

    def test_retry_after_and_throttles_prevent_replay(self):
        for status, headers in [(503, {"Retry-After": "7200"}), (429, {}), (403, {})]:
            with self.subTest(status=status):
                Source.objects.filter(pk=self.source.pk).update(
                    checked=None, retry_after=None
                )
                with patch.object(
                    PublicReader,
                    "_read_once",
                    side_effect=httpx.HTTPStatusError(
                        "wait",
                        request=httpx.Request("GET", "https://example.org"),
                        response=httpx.Response(status, headers=headers),
                    ),
                ) as read:
                    refresh(self.source.pk)
                self.source.refresh_from_db()
                self.assertEqual(read.call_count, 1)
                self.assertGreater(
                    self.source.next_due,
                    now() + timedelta(minutes=119 if headers else 59),
                )


class SindhIssuers(SimpleTestCase):
    bank = """<tr><td>S-123</td><td><a href="/wp-content/uploads/Office Space.pdf">Office</a></td>
        <td>Advertisement</td><td>01-Dec-26</td><td>31-Dec-2026</td><td>01-Jan-2027</td></tr>"""
    police = dict(
        id=416,
        title="Repair &amp; maintenance",
        unit="Test",
        created_at="10-12-2026",
        closing_date="30-12-2026",
        path="<object data='https://sindhpolice.gov.pk/storage/tenders/a.pdf'></object>",
    )

    def setUp(self):
        from datetime import date

        clock = patch("desk.portals.localdate", return_value=date(2026, 12, 18))
        clock.start()
        self.addCleanup(clock.stop)

    def bank_rows(self, body):
        return parse(
            "SB", html.fromstring('<table id="tenders-table">' + body + "</table>")
        )

    def test_bank_revision_dates_and_reports(self):
        report = (
            "<tr><td>S-456</td><td>BER hoisted</td><td></td><td></td><td></td></tr>"
        )
        rows, bad = self.bank_rows(
            report + self.bank + self.bank.replace("31-Dec", "23-Dec")
        )
        self.assertEqual((len(rows), bad), (1, 0))
        row = rows[0]
        self.assertEqual(row["reference"], "SB-S-123")
        self.assertEqual(row["deadline"].isoformat(), "2026-12-31")
        self.assertEqual(row["published"].isoformat(), "2026-12-01")
        self.assertIn("Office%20Space.pdf", row["source"])

    def test_bank_cancellation_and_unsafe_link(self):
        rows, _ = self.bank_rows(
            "<tr><td>S-123</td><td>Cancellation Notification</td></tr>"
            + self.bank.replace("/wp-content", "//example.org")
        )
        self.assertTrue(rows[0]["cancelled"])
        self.assertEqual(rows[0]["source"], "https://www.sindhbank.com.pk/tenders/")

    def test_empty_recent_window_and_unrecognized_page(self):
        self.assertEqual(self.bank_rows(self.bank.replace("Dec", "May")), ([], 0))
        with self.assertRaises(ValueError):
            self.bank_rows("<tr><td>Under maintenance</td></tr>")

    def test_police_only_maps_public_fields(self):
        rows, bad = parse(
            "SP",
            {
                "data": [
                    dict(self.police, user={"email": "test@example.org"}),
                    dict(self.police, closing_date=None),
                ]
            },
        )
        self.assertEqual((len(rows), bad), (1, 1))
        self.assertNotIn("user", rows[0])
        self.assertEqual(rows[0]["reference"], "SP-416")
        self.assertEqual(rows[0]["title"], "Repair & maintenance")
        self.assertTrue(rows[0]["source"].endswith("/storage/tenders/a.pdf"))
        self.assertEqual(rows[0]["deadline"].isoformat(), "2026-12-30")

    @patch("desk.portals.time.sleep")
    def test_police_listing_headers_and_safe_fallback(self, sleep):
        def serve(req):
            if req.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nAllow: /")
            self.assertEqual(req.url.params["length"], "100")
            self.assertEqual(req.headers["X-Requested-With"], "XMLHttpRequest")
            return httpx.Response(
                200,
                json={
                    "data": [
                        dict(
                            self.police,
                            path="<object data='https://example.org/b.pdf'>",
                        )
                    ]
                },
            )

        with httpx.Client(transport=httpx.MockTransport(serve)) as client:
            batches = list(PublicReader("SP", client).pages())
        self.assertEqual(
            batches[0][0][0]["source"], "https://sindhpolice.gov.pk/tenders"
        )
