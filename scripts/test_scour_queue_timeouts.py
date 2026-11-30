import asyncio
import os
import sys
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from scripts.auto_scour import (
    auto_blacklist,
    deduplicate_site_queries,
    fetch_job_description,
    pre_filter_job_before_jd,
)


class TestScourQueueTimeoutsAndDedup(unittest.TestCase):
    def test_deduplicate_site_queries_static_url(self):
        cfg = {"search_url": "https://example.com/jobs"}
        pairs = deduplicate_site_queries(cfg, ["QA", "SDET", "Automation"], ["Seattle", "Remote", "Bellevue"])
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0], ("QA", "Seattle"))

    def test_deduplicate_site_queries_term_only(self):
        cfg = {"search_url": "https://example.com/jobs?q={search_term}"}
        pairs = deduplicate_site_queries(cfg, ["QA", "SDET", "Automation"], ["Seattle", "Remote", "Bellevue"])
        self.assertEqual(len(pairs), 3)
        self.assertEqual([p[0] for p in pairs], ["QA", "SDET", "Automation"])

    def test_deduplicate_site_queries_full_params(self):
        cfg = {"search_url": "https://example.com/jobs?q={search_term}&l={location}"}
        pairs = deduplicate_site_queries(cfg, ["QA", "SDET"], ["Seattle", "Remote"])
        self.assertEqual(len(pairs), 4)

    def test_deduplicate_site_queries_interactive_search_input(self):
        cfg = {"search_url": "https://layoffsandhires.com/", "search_input_selector": "input[type='search']"}
        pairs = deduplicate_site_queries(cfg, ["QA", "SDET"], ["Seattle", "Remote"])
        self.assertEqual(len(pairs), 2)

    def test_pre_filter_job_before_jd_disqualifies_explicit_and_keeps_unspecified(self):
        profile = {
            "config": {
                "search": {"title_keywords_negative": ["intern", "sales"]},
                "location": {
                    "allowed_countries": ["United States", "US"],
                    "target_states": ["WA", "Washington"],
                    "preferred_cities": ["Seattle", "Redmond", "Bellevue"],
                    "allow_remote": True,
                    "require_local_or_remote": True,
                },
            }
        }

        # Negative title -> skip JD fetch
        r1 = pre_filter_job_before_jd({"title": "QA Intern", "location": "Seattle, WA", "url": "https://a.com/1"}, profile)
        self.assertTrue(any("Negative Title" in r for r in r1))

        # Foreign location -> skip JD fetch
        r2 = pre_filter_job_before_jd({"title": "Senior QA Engineer", "location": "London, UK", "url": "https://a.com/2"}, profile)
        self.assertTrue(len(r2) > 0)

        # Out-of-state non-remote header -> skip JD fetch
        r3 = pre_filter_job_before_jd({"title": "Senior QA Engineer", "location": "Austin, TX", "url": "https://a.com/3"}, profile)
        self.assertTrue(len(r3) > 0)

        # Unspecified location -> MUST proceed to JD fetch (no false negative!)
        r4 = pre_filter_job_before_jd({"title": "Senior QA Engineer", "location": "", "url": "https://a.com/4"}, profile)
        self.assertEqual(r4, [])

        # Target city -> MUST proceed to JD fetch
        r5 = pre_filter_job_before_jd({"title": "Senior QA Engineer", "location": "Seattle, WA", "url": "https://a.com/5"}, profile)
        self.assertEqual(r5, [])

        # US Remote -> MUST proceed to JD fetch
        r6 = pre_filter_job_before_jd({"title": "Senior QA Engineer", "location": "Remote, US", "url": "https://a.com/6"}, profile)
        self.assertEqual(r6, [])

        # Noisy fallback location capturing company name -> MUST NOT pre-reject before JD fetch!
        r7 = pre_filter_job_before_jd({"title": "Senior QA Engineer", "company": "Cohere Health", "location": "Cohere Health", "url": "https://a.com/7"}, profile)
        self.assertEqual(r7, [])

        # Unrecognized non-state string -> MUST NOT pre-reject before JD fetch!
        r8 = pre_filter_job_before_jd({"title": "Senior QA Engineer", "company": "Acme", "location": "Hybrid Flexible", "url": "https://a.com/8"}, profile)
        self.assertEqual(r8, [])

    def test_jd_timeout_does_not_count_semaphore_wait_time(self):
        async def _run():
            sem = asyncio.Semaphore(1)
            await sem.acquire()

            async def release_later():
                # Hold semaphore longer than op_timeout_sec (0.25s) to prove queue wait doesn't timeout!
                await asyncio.sleep(0.35)
                sem.release()

            mock_page = AsyncMock()
            mock_resp = MagicMock()
            mock_resp.status = 200
            mock_page.goto = AsyncMock(return_value=mock_resp)
            mock_page.title = AsyncMock(return_value="Senior QA Engineer")
            mock_page.url = "https://example.com/job/123"
            mock_page.evaluate = AsyncMock(side_effect=["body preview", "Full JD text with Python and Playwright requirements."])
            mock_page.close = AsyncMock()

            mock_ctx = AsyncMock()
            mock_ctx.new_page = AsyncMock(return_value=mock_page)

            with patch("scripts.auto_scour.is_domain_reachable", new=AsyncMock(return_value=True)):
                releaser = asyncio.create_task(release_later())
                jd = await fetch_job_description(
                    mock_ctx,
                    "https://example.com/job/123",
                    sem,
                    op_timeout_sec=0.25,
                    nav_timeout_ms=5000,
                )
                await releaser

            self.assertIn("Full JD text", jd)

        asyncio.run(_run())

    def test_auto_blacklist_protects_shared_platforms(self):
        bl = set()
        auto_blacklist("https://boards.greenhouse.io/spacex/jobs/1", "ERR_HTTP2_PROTOCOL_ERROR", blacklist_set=bl)
        auto_blacklist("https://www.linkedin.com/jobs/view/123", "ERR_HTTP2_PROTOCOL_ERROR", blacklist_set=bl)
        self.assertNotIn("boards.greenhouse.io", bl)
        self.assertNotIn("www.linkedin.com", bl)


if __name__ == "__main__":
    unittest.main()
