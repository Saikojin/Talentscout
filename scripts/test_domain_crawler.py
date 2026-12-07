import asyncio
import os
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import scripts.database as db_mod
import scripts.profile as profile_mod
from scripts.auto_scour import parse_args
from scripts.domain_crawler import (
    _crawl_job_board_domain,
    run_domain_queue_crawl,
)
from scripts.rate_limiter import DomainThrottle
from scripts.scour_telemetry import ScourTelemetry


class TestDomainCrawler(unittest.TestCase):
    def setUp(self):
        self._orig_db = db_mod.DB_PATH
        self._tmp_dir = tempfile.TemporaryDirectory()
        db_mod.DB_PATH = os.path.join(self._tmp_dir.name, "test_domain_crawler.db")
        profile_mod.invalidate_cache()
        db_mod.init_db()
        profile_mod.seed_default_profile()

        sid = db_mod.add_site(
            "BuiltIn",
            "https://builtin.com/jobs?search={search_term}",
            ".job-card",
            "h2",
            ".co",
            "a",
        )
        db_mod.add_search_config(sid, ["Senior QA Engineer"], ["Seattle"], {})

        sid2 = db_mod.add_site(
            "BlockedBoard",
            "https://blocked.example/jobs?q={search_term}",
            ".job-card",
            "h2",
            ".co",
            "a",
        )
        db_mod.add_search_config(sid2, ["QA"], ["Seattle"], {})

        db_mod.add_company("Direct Studio", "https://careers.directstudio.example/jobs", "", "", "", "")

    def tearDown(self):
        db_mod.DB_PATH = self._orig_db
        profile_mod.invalidate_cache()
        self._tmp_dir.cleanup()

    def test_parse_args_domain_queue_flags(self):
        parsed = parse_args(["--domain-queue", "--mode", "full", "--max-pages", "5", "--time-budget", "35", "--max-domains", "3", "--nav-timeout", "60", "--jd-timeout", "45"])
        self.assertTrue(parsed.domain_queue)
        self.assertEqual(parsed.mode, "full")
        self.assertEqual(parsed.max_pages, 5)
        self.assertEqual(parsed.time_budget, 35.0)
        self.assertEqual(parsed.max_domains, 3)
        self.assertEqual(parsed.nav_timeout, 60.0)
        self.assertEqual(parsed.jd_timeout, 45.0)

    def test_job_board_pagination_early_stop_and_checkpoint_resume(self):
        db_mod.sync_crawl_domains()
        dom = db_mod.claim_next_domain(allowed_kinds=["job_board"], target_domain="board:builtin.com")
        self.assertEqual(dom["domain_key"], "board:builtin.com")

        pages_seen = []

        async def fake_scrape_site(context, site_name, site_info, config, term, loc, sem, telemetry=None, target_page=1, **kwargs):
            pages_seen.append(target_page)
            if target_page <= 2:
                return [{
                    "title": f"Senior QA Engineer P{target_page}",
                    "company": "Acme",
                    "url": f"https://builtin.com/job/qa-{target_page}",
                    "location": "Seattle, WA",
                    "description": "Senior QA Engineer building Python Playwright Karate Kubernetes CI automation tests in Seattle WA.",
                    "priority": 1,
                }]
            return []  # Page 3 empty -> must stop before pages 4 and 5!

        configs = db_mod.get_all_search_configs()
        tel = ScourTelemetry()
        throttle = DomainThrottle(custom_policies={"DEFAULT": {"max_concurrency": 1, "min_delay": 0.0, "max_delay": 0.0, "cooldown": 60}})

        # 1) Force checkpoint after page 1 by passing an already-expired deadline
        with patch("scripts.auto_scour.scrape_site", new=fake_scrape_site):
            rep1 = asyncio.run(_crawl_job_board_domain(
                dom, None, configs, set(), tel, throttle, set(),
                max_pages=5, deadline=0.0, dry_run=False,
            ))

        self.assertEqual(rep1["outcome"], "checkpointed")
        self.assertEqual(rep1["cursor"], {"step_index": 0, "next_page": 2})
        self.assertEqual(pages_seen, [1])

        db_mod.checkpoint_domain_cursor(dom["domain_key"], rep1["cursor"], duration_sec=rep1["duration_sec"], discovered_count=rep1["discovered"], run_id="r1")

        # 2) Next claim MUST resume board:builtin.com at page 2, hit empty page 3, and stop early (skipping pages 4 & 5!)
        dom_resumed = db_mod.claim_next_domain(allowed_kinds=["job_board"])
        self.assertEqual(dom_resumed["domain_key"], "board:builtin.com")
        self.assertEqual(dom_resumed["cursor"], {"step_index": 0, "next_page": 2})

        with patch("scripts.auto_scour.scrape_site", new=fake_scrape_site):
            rep2 = asyncio.run(_crawl_job_board_domain(
                dom_resumed, None, configs, set(), tel, throttle, set(),
                max_pages=5, deadline=None, dry_run=False,
            ))

        self.assertEqual(rep2["outcome"], "completed")
        self.assertIsNone(rep2["cursor"])
        self.assertEqual(pages_seen, [1, 2, 3])  # Stopped cleanly on empty page 3!

    def test_incremental_cursor_persists_per_page_even_without_final_checkpoint(self):
        db_mod.sync_crawl_domains()
        dom = db_mod.claim_next_domain(allowed_kinds=["job_board"], target_domain="board:builtin.com")

        async def fake_scrape_site(context, site_name, site_info, config, term, loc, sem, telemetry=None, target_page=1, **kwargs):
            if target_page == 1:
                return [{
                    "title": "Senior QA Engineer P1",
                    "company": "Acme",
                    "url": "https://builtin.com/job/qa-1",
                    "location": "Seattle, WA",
                    "description": "Senior QA Engineer building Python Playwright Karate Kubernetes CI automation tests in Seattle WA.",
                    "priority": 1,
                }]
            # Simulate an inner-loop deadline expiring while on page 2
            raise RuntimeError("Simulated mid-page crash")

        configs = db_mod.get_all_search_configs()
        tel = ScourTelemetry()
        throttle = DomainThrottle(custom_policies={"DEFAULT": {"max_concurrency": 1, "min_delay": 0.0, "max_delay": 0.0, "cooldown": 60}})

        with patch("scripts.auto_scour.scrape_site", new=fake_scrape_site):
            with self.assertRaises(RuntimeError):
                asyncio.run(_crawl_job_board_domain(
                    dom, None, configs, set(), tel, throttle, set(),
                    max_pages=5, deadline=None, dry_run=False,
                ))

        # Even though page 2 crashed before checkpoint_domain_cursor ran, page 1's progress was persisted!
        resumed = db_mod.claim_next_domain(allowed_kinds=["job_board"], target_domain="board:builtin.com")
        self.assertEqual(resumed["cursor"], {"step_index": 0, "next_page": 2})

    def test_blocked_domain_triggers_backoff_and_dry_run_is_side_effect_free(self):
        async def fake_scrape_blocked(context, site_name, site_info, config, term, loc, sem, telemetry=None, target_page=1, **kwargs):
            if telemetry:
                telemetry.record_block(site_name, "https://blocked.example/jobs?q=QA", "Cloudflare Challenge", "Just a moment...")
            return []

        async def fake_scrape_company(context, company, sem, **kwargs):
            return []

        fake_browser = AsyncMock()
        fake_browser.close = AsyncMock()
        fake_p = MagicMock()
        fake_p.chromium.launch = AsyncMock(return_value=fake_browser)
        fake_pw_cm = AsyncMock()
        fake_pw_cm.__aenter__ = AsyncMock(return_value=fake_p)
        fake_pw_cm.__aexit__ = AsyncMock(return_value=False)

        with patch("playwright.async_api.async_playwright", return_value=fake_pw_cm), \
             patch("scripts.domain_crawler.create_stealth_context", new=AsyncMock(return_value=AsyncMock())), \
             patch("scripts.auto_scour.scrape_site", new=fake_scrape_blocked), \
             patch("scripts.auto_scour.scrape_company", new=fake_scrape_company):
            # Dry run must NOT mutate crawl_domains status
            dry_summary = asyncio.run(run_domain_queue_crawl(
                mode="full", max_pages=5, max_domains=1, target_domain="board:blocked.example", dry_run=True
            ))
            self.assertEqual(dry_summary["domains_processed"], 1)
            self.assertEqual(dry_summary["domain_reports"][0]["outcome"], "blocked")

            # Verify DB status is still pending after dry_run
            conn = db_mod.create_connection()
            row = conn.execute("SELECT status, consecutive_failures FROM crawl_domains WHERE domain_key = 'board:blocked.example'").fetchone()
            conn.close()
            self.assertEqual(row[0], "pending")
            self.assertEqual(row[1], 0)

            # Real run puts board:blocked.example into cooldown with failure count 1
            live_summary = asyncio.run(run_domain_queue_crawl(
                mode="full", max_pages=5, max_domains=1, target_domain="board:blocked.example", dry_run=False
            ))
            self.assertEqual(live_summary["domain_reports"][0]["outcome"], "blocked")
            conn = db_mod.create_connection()
            row2 = conn.execute("SELECT status, consecutive_failures, last_error FROM crawl_domains WHERE domain_key = 'board:blocked.example'").fetchone()
            conn.close()
            self.assertEqual(row2[0], "cooldown")
            self.assertEqual(row2[1], 1)
            self.assertIn("Cloudflare Challenge", row2[2])


if __name__ == "__main__":
    unittest.main()
