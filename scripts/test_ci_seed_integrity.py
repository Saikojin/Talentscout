import json
import os
import sys
import tempfile
import unittest

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import scripts.database as db_mod
from scripts.ingest_companies import ingest_companies
from scripts.migrate_jsons_to_db import migrate


class TestCISeedIntegrity(unittest.TestCase):
    def setUp(self):
        self._orig_db = db_mod.DB_PATH
        self._tmp_dir = tempfile.TemporaryDirectory()
        db_mod.DB_PATH = os.path.join(self._tmp_dir.name, "test_seed.db")
        db_mod.init_db()

    def tearDown(self):
        db_mod.DB_PATH = self._orig_db
        self._tmp_dir.cleanup()

    def test_ingest_companies_preserves_and_backfills_ats_metadata(self):
        fixture_path = os.path.join(self._tmp_dir.name, "companies.json")
        # First insert a legacy row missing ats_type/ats_url
        db_mod.add_company(
            name="Acme Corp",
            careers_url="https://boards.greenhouse.io/acme",
            job_card_selector="",
            title_selector="",
            company_selector="",
            job_url_selector="",
        )

        payload = [
            {
                "name": "Acme Corp",
                "careers_url": "https://boards.greenhouse.io/acme",
                "ats_type": "greenhouse",
                "ats_url": "https://boards.greenhouse.io/acme",
                "countries": ["United States"],
            },
            {
                "name": "Widget Labs",
                "careers_url": "https://widget.wd5.myworkdayjobs.com/careers",
                "ats_type": "workday",
                "ats_url": "https://widget.wd5.myworkdayjobs.com/careers",
                "industry_category": "tech",
            },
            {
                "name": "Direct Co",
                "careers_url": "https://directco.example/careers",
            },
        ]
        with open(fixture_path, "w", encoding="utf-8") as f:
            json.dump(payload, f)

        stats = ingest_companies(fixture_path)
        self.assertEqual(stats["inserted"], 2)
        self.assertEqual(stats["updated"], 1)

        companies = {c["name"]: c for c in db_mod.get_all_companies()}
        self.assertEqual(companies["Acme Corp"]["ats_type"], "greenhouse")
        self.assertEqual(companies["Acme Corp"]["ats_url"], "https://boards.greenhouse.io/acme")
        self.assertEqual(companies["Widget Labs"]["ats_type"], "workday")
        self.assertIsNone(companies["Direct Co"]["ats_type"])

        # Second run must be completely idempotent
        stats_again = ingest_companies(fixture_path)
        self.assertEqual(stats_again["inserted"], 0)
        self.assertEqual(stats_again["updated"], 0)

    def test_migrate_jsons_is_idempotent_and_deduplicates_search_configs(self):
        selectors_path = os.path.join(self._tmp_dir.name, "site_selectors.json")
        sites_path = os.path.join(self._tmp_dir.name, "job_search_sites.json")

        with open(selectors_path, "w", encoding="utf-8") as f:
            json.dump({
                "BuiltIn": {
                    "search_url": "https://builtin.com/jobs?search={search_term}",
                    "job_card_selector": ".job-card",
                    "title_selector": "h2",
                    "company_selector": ".company",
                    "job_url_selector": "a",
                    "location_selector": ".loc",
                },
                "Layoffs & Hires": {
                    "search_url": "https://layoffsandhires.com/",
                    "search_input_selector": "input[type='search']",
                    "expand_button_selector": "button.matches-more",
                    "job_card_selector": "li",
                    "is_career_directory": True,
                },
            }, f)

        with open(sites_path, "w", encoding="utf-8") as f:
            json.dump({
                "job_search_sites": [
                    {"name": "BuiltIn", "search_terms": ["QA"], "locations": ["Seattle"]},
                    {"name": "Layoffs & Hires", "search_terms": ["QA"], "locations": ["Remote"]},
                ]
            }, f)

        migrate(config_file=selectors_path, sites_file=sites_path)
        migrate(config_file=selectors_path, sites_file=sites_path)

        configs = db_mod.get_all_search_configs()
        self.assertEqual(len(configs), 2)
        by_name = {c["site_name"]: c for c in configs}
        self.assertEqual(by_name["BuiltIn"]["location_selector"], ".loc")
        self.assertEqual(by_name["Layoffs & Hires"]["search_input_selector"], "input[type='search']")
        self.assertEqual(by_name["Layoffs & Hires"]["is_career_directory"], 1)

        # Simulate legacy duplicate row and verify deduplicate_search_configs removes it
        db_mod.add_search_config(by_name["BuiltIn"]["site_id"], ["QA"], ["Seattle"], {})
        self.assertEqual(len(db_mod.get_all_search_configs()), 3)
        removed = db_mod.deduplicate_search_configs()
        self.assertEqual(removed, 1)
        self.assertEqual(len(db_mod.get_all_search_configs()), 2)

    def test_greenhouse_boards_not_in_blacklist(self):
        bl_path = os.path.join(BASE_DIR, "blacklist.json")
        with open(bl_path, "r", encoding="utf-8") as f:
            bl = json.load(f)
        self.assertNotIn("boards.greenhouse.io", bl)

    def test_ci_bootstrap_list_profile_ids_stdout_is_strictly_numeric(self):
        import contextlib
        import io
        import scripts.ci_bootstrap as ci_mod
        import scripts.profile as profile_mod

        profile_mod.invalidate_cache()
        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
            ci_mod.main(["--list-profile-ids", "--skip-companies"])

        out = stdout_buf.getvalue().strip()
        self.assertTrue(out, "Expected at least one profile ID on stdout")
        tokens = out.split()
        self.assertTrue(all(t.isdigit() for t in tokens), f"Polluted stdout: {out!r}")
        self.assertNotIn("\n", out)
        profile_mod.invalidate_cache()


if __name__ == "__main__":
    unittest.main()
