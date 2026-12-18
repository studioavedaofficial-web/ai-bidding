from datetime import timedelta
from unittest.mock import patch

import httpx
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.utils.timezone import localdate

from portal.public import read_page


@override_settings(ROOT_URLCONF="portal.public")
class PublicDeployment(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_public_scope(self):
        response = self.client.get("/")
        self.assertContains(response, "Open tenders")
        for url in (
            "/billing/",
            "/login/",
            "/admin/",
            "/register/",
            "/listings/SD/",
            "/listings/KP/?q=x",
        ):
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post("/listings/FED/").status_code, 405)

    @patch("portal.public.read_page")
    def test_cache_and_portal_failure(self, read):
        read.side_effect = [
            httpx.ConnectTimeout("unavailable"),
            dict(rows=[], checked="ok", partial=False),
        ]
        self.assertIsNone(self.client.get("/listings/PB/").json()["checked"])
        response = self.client.get("/listings/PB/")
        self.assertIn("s-maxage=900", response["Vercel-CDN-Cache-Control"])
        self.assertEqual(read.call_count, 1)
        self.assertEqual(self.client.get("/listings/SB/").json()["checked"], "ok")

    @patch("portal.public.PublicReader.pages")
    def test_only_open_public_fields(self, pages):
        today = localdate()
        row = dict(
            reference="A",
            title="Roads",
            department="Buyer",
            city="Lahore",
            category="Works",
            published=today,
            deadline=today + timedelta(days=2),
            source="https://unknown.invalid/",
            other="Not public",
        )
        pages.return_value = iter(
            [
                (
                    [
                        row,
                        dict(row, reference="B", cancelled=True),
                        dict(row, reference="C", deadline=today - timedelta(days=1)),
                    ],
                    1,
                )
            ]
        )
        data = read_page("PB")
        self.assertEqual(len(data["rows"]), 1)
        self.assertTrue(data["partial"])
        self.assertNotIn("other", data["rows"][0])
        self.assertTrue(
            data["rows"][0]["url"].startswith("https://eproc.punjab.gov.pk/")
        )
