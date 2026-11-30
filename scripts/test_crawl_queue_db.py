import os
import sys
import tempfile
import unittest

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import scripts.database as db_mod


class TestCrawlQueueDB(unittest.TestCase):
    def setUp(self):
        self._orig_db = db_mod.DB_PATH
        self._tmp_dir = tempfile.TemporaryDirectory()
        db_mod.DB_PATH = os.path.join(self._tmp_dir.name, "test_queue.db")
        db_mod.init_db()

        # Seed 1 ATS company, 1 job board, 1 direct company, 1 blacklisted direct company
        sid = db_mod.add_site("BuiltIn", "https://builtin.com/jobs?search={search_term}", ".card", "h2", ".co", "a")
        db_mod.add_search_config(sid, ["QA"], ["Seattle"], {})
        db_mod.add_company("Acme GH", "https://boards.greenhouse.io/acme", "", "", "", "", ats_type="greenhouse", ats_url="https://boards.greenhouse.io/acme")
        db_mod.add_company("Widget Direct", "https://careers.widget.example/jobs", "", "", "", "")
        db_mod.add_company("Bad Co", "https://dead.example/jobs", "", "", "", "")

    def tearDown(self):
        db_mod.DB_PATH = self._orig_db
        self._tmp_dir.cleanup()

    def test_sync_and_priority_order_with_checkpoint_resume(self):
        sync_res = db_mod.sync_crawl_domains(blacklist_set={"dead.example"})
        self.assertEqual(sync_res["inserted"], 3)
        self.assertEqual(sync_res["total"], 3)

        # Idempotent second sync
        sync_again = db_mod.sync_crawl_domains(blacklist_set={"dead.example"})
        self.assertEqual(sync_again["inserted"], 0)
        self.assertEqual(sync_again["total"], 3)

        # 1st claim MUST be Tier 0 (ats:greenhouse)
        d0 = db_mod.claim_next_domain()
        self.assertIsNotNone(d0)
        self.assertEqual(d0["domain_key"], "ats:greenhouse")
        self.assertEqual(d0["source_kind"], "ats_host")

        # Checkpoint mid-domain -> next claim MUST resume ats:greenhouse (never jump ahead!)
        db_mod.checkpoint_domain_cursor("ats:greenhouse", {"last_company_id": 42}, duration_sec=12.5, discovered_count=5, run_id="r1")
        d0_resume = db_mod.claim_next_domain()
        self.assertEqual(d0_resume["domain_key"], "ats:greenhouse")
        self.assertEqual(d0_resume["cursor"], {"last_company_id": 42})

        # Complete Tier 0 -> next claim MUST be Tier 1 (board:builtin.com)
        db_mod.complete_domain("ats:greenhouse", duration_sec=20.0, discovered_count=10, passed_count=2, run_id="r2")
        d1 = db_mod.claim_next_domain()
        self.assertEqual(d1["domain_key"], "board:builtin.com")
        self.assertEqual(d1["source_kind"], "job_board")

        # Complete Tier 1 -> next claim MUST be Tier 2 (direct:careers.widget.example)
        db_mod.complete_domain("board:builtin.com", duration_sec=30.0, discovered_count=15, passed_count=3, run_id="r2")
        d2 = db_mod.claim_next_domain()
        self.assertEqual(d2["domain_key"], "direct:careers.widget.example")
        self.assertEqual(d2["source_kind"], "direct_company")

        # Complete Tier 2 -> all domains are now in refresh window, claim_next_domain returns None
        db_mod.complete_domain("direct:careers.widget.example", duration_sec=8.0, discovered_count=1, passed_count=0, run_id="r2")
        self.assertIsNone(db_mod.claim_next_domain())

    def test_exponential_backoff_and_24h_coverage_summary(self):
        db_mod.sync_crawl_domains(blacklist_set={"dead.example"})
        d0 = db_mod.claim_next_domain()
        db_mod.complete_domain(d0["domain_key"], duration_sec=5.0, discovered_count=4, passed_count=1, run_id="r10")

        d1 = db_mod.claim_next_domain()
        b1 = db_mod.defer_domain_with_backoff(d1["domain_key"], "HTTP 403 Cloudflare", duration_sec=6.0, block_count=3, run_id="r10", base_hours=6.0)
        self.assertEqual(b1["consecutive_failures"], 1)
        self.assertEqual(b1["backoff_hours"], 6.0)

        # Second failure doubles backoff to 12h
        b2 = db_mod.defer_domain_with_backoff(d1["domain_key"], "HTTP 403 Cloudflare", duration_sec=4.0, block_count=2, run_id="r11", base_hours=6.0)
        self.assertEqual(b2["consecutive_failures"], 2)
        self.assertEqual(b2["backoff_hours"], 12.0)

        # Cooled-down domain should NOT be claimed next -> moves to direct company
        d_next = db_mod.claim_next_domain()
        self.assertEqual(d_next["domain_key"], "direct:careers.widget.example")

        cov = db_mod.get_24h_coverage_summary(hours=24)
        self.assertEqual(cov["domains_completed_window"], 1)
        self.assertEqual(cov["domains_blocked_window"], 1)
        self.assertEqual(cov["discovered_window"], 4)
        self.assertEqual(cov["passed_window"], 1)
        self.assertEqual(len(cov["problem_domains"]), 1)
        self.assertEqual(cov["problem_domains"][0]["domain_key"], d1["domain_key"])
        self.assertEqual(cov["problem_domains"][0]["consecutive_failures"], 2)

    def test_allowed_kinds_filtering_for_fast_mode(self):
        db_mod.sync_crawl_domains(blacklist_set={"dead.example"})
        # Fast mode only allows ats_host + job_board (skips direct_company)
        d0 = db_mod.claim_next_domain(allowed_kinds=["ats_host", "job_board"])
        db_mod.complete_domain(d0["domain_key"], run_id="r1")
        d1 = db_mod.claim_next_domain(allowed_kinds=["ats_host", "job_board"])
        db_mod.complete_domain(d1["domain_key"], run_id="r1")
        # Now only direct_company remains -> fast mode returns None!
        self.assertIsNone(db_mod.claim_next_domain(allowed_kinds=["ats_host", "job_board"]))
        # Full mode claims the direct company!
        d2 = db_mod.claim_next_domain(allowed_kinds=["ats_host", "job_board", "direct_company"])
        self.assertEqual(d2["domain_key"], "direct:careers.widget.example")


if __name__ == "__main__":
    unittest.main()
