import asyncio
import os
import sys
import unittest

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from scripts.ats_adapters import index as ats_index
from scripts.ats_adapters import smartrecruiters, workday
from scripts.rate_limiter import DomainThrottle


class _FakeResp:
    def __init__(self, status, payload):
        self.status = status
        self._payload = payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def json(self):
        return self._payload


class _FakeSession:
    def __init__(self, post_map=None, get_map=None):
        self.post_map = post_map or {}
        self.get_map = get_map or {}
        self.post_calls = []
        self.get_calls = []

    def post(self, url, json=None, headers=None, timeout=None):
        offset = (json or {}).get("offset", 0)
        self.post_calls.append((url, offset))
        key = (url, offset)
        if key in self.post_map:
            return self.post_map[key]
        return _FakeResp(404, {})

    def get(self, url, headers=None, timeout=None):
        self.get_calls.append(url)
        if url in self.get_map:
            return self.get_map[url]
        return _FakeResp(404, {})


class TestATSAdapters(unittest.TestCase):
    def test_workday_paginates_and_fetches_filtered_json_details(self):
        base_ep = "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/jobs"
        session = _FakeSession(
            post_map={
                (base_ep, 0): _FakeResp(200, {
                    "total": 3,
                    "jobPostings": [
                        {"title": "Senior QA Engineer", "locationsText": "Seattle, WA", "externalPath": "/job/qa-1", "country": "US"},
                        {"title": "Sales Intern", "locationsText": "London, UK", "externalPath": "/job/sales-2", "country": "GB"},
                    ],
                }),
                (base_ep, 2): _FakeResp(200, {
                    "total": 3,
                    "jobPostings": [
                        {"title": "Staff SDET", "locationsText": "Remote, US", "externalPath": "/job/sdet-3", "country": "US"},
                    ],
                }),
            },
            get_map={
                "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/job/qa-1": _FakeResp(200, {
                    "jobPostingInfo": {"jobDescription": "<p>Build <b>Playwright</b> &amp; Python tests.</p>"}
                }),
                "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/job/sdet-3": _FakeResp(200, {
                    "jobPostingInfo": {"jobDescription": "<div>Lead Karate &amp; Kubernetes QA.</div>"}
                }),
            },
        )

        jobs = asyncio.run(workday.fetch_jobs(
            session,
            "Acme",
            "https://acme.wd5.myworkdayjobs.com/en-US/Careers",
            max_pages=5,
            page_size=2,
            fetch_descriptions=True,
            should_fetch_detail=lambda j: j["country"] == "US",
            detail_delay=0.0,
        ))

        self.assertEqual(len(jobs), 3)
        by_title = {j["title"]: j for j in jobs}
        self.assertIn("Playwright & Python tests", by_title["Senior QA Engineer"]["description"])
        self.assertIn("Karate & Kubernetes QA", by_title["Staff SDET"]["description"])
        # Detail endpoint should NOT have been called for the filtered-out GB role
        self.assertEqual(by_title["Sales Intern"]["description"], "")
        self.assertEqual(len(session.get_calls), 2)

    def test_smartrecruiters_paginates_and_fetches_json_details(self):
        session = _FakeSession(
            get_map={
                "https://api.smartrecruiters.com/v1/companies/acme/postings?limit=2&offset=0": _FakeResp(200, {
                    "content": [
                        {"id": "101", "name": "QA Architect", "location": {"city": "Seattle", "region": "WA", "country": "us", "remote": False}},
                        {"id": "102", "name": "SDET", "location": {"city": "Bellevue", "region": "WA", "country": "us", "remote": True}},
                    ]
                }),
                "https://api.smartrecruiters.com/v1/companies/acme/postings?limit=2&offset=2": _FakeResp(200, {
                    "content": [
                        {"id": "103", "name": "Test Lead", "location": {"city": "Redmond", "region": "WA", "country": "us", "remote": False}},
                    ]
                }),
                "https://api.smartrecruiters.com/v1/companies/acme/postings/101": _FakeResp(200, {
                    "jobAd": {"sections": {"jobDescription": {"text": "<p>Own QA automation.</p>"}, "qualifications": {"text": "<ul><li>Python</li></ul>"}}}
                }),
                "https://api.smartrecruiters.com/v1/companies/acme/postings/102": _FakeResp(200, {
                    "jobAd": {"sections": {"jobDescription": {"text": "<p>Build CI pipelines.</p>"}}}
                }),
                "https://api.smartrecruiters.com/v1/companies/acme/postings/103": _FakeResp(200, {
                    "jobAd": {"sections": {"jobDescription": {"text": "<p>Lead release QA.</p>"}}}
                }),
            }
        )

        jobs = asyncio.run(smartrecruiters.fetch_jobs(
            session,
            "Acme",
            "https://careers.smartrecruiters.com/acme",
            max_pages=5,
            page_size=2,
            fetch_descriptions=True,
            detail_delay=0.0,
        ))

        self.assertEqual(len(jobs), 3)
        self.assertIn("Own QA automation", jobs[0]["description"])
        self.assertIn("Python", jobs[0]["description"])
        self.assertTrue(jobs[1]["location"].startswith("Remote,"))

    def test_route_company_respects_domain_throttle_cooldown(self):
        throttle = DomainThrottle()
        throttle.trip_circuit_breaker("https://acme.wd5.myworkdayjobs.com/Careers", reason="HTTP 429", cooldown_seconds=60)
        session = _FakeSession()
        jobs = asyncio.run(ats_index.route_company(
            session,
            "Acme",
            "workday",
            "https://acme.wd5.myworkdayjobs.com/Careers",
            throttle=throttle,
        ))
        self.assertEqual(jobs, [])
        self.assertEqual(session.post_calls, [])

    def test_route_company_retries_transient_timeout_with_throttle(self):
        throttle = DomainThrottle({
            "acme.wd5.myworkdayjobs.com": {"max_concurrency": 1, "min_delay": 0.0, "max_delay": 0.0, "cooldown": 60}
        })
        calls = 0

        async def flaky_fetch(session, company_name, ats_url, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise asyncio.TimeoutError("simulated timeout")
            return [{"title": "QA Engineer", "company": company_name, "url": "https://acme.wd5.myworkdayjobs.com/job/1"}]

        session = _FakeSession()
        sem = asyncio.Semaphore(2)
        with unittest.mock.patch.object(workday, "fetch_jobs", side_effect=flaky_fetch), \
             unittest.mock.patch("scripts.ats_adapters.index.asyncio.sleep", return_value=None):
            jobs = asyncio.run(ats_index.route_company(
                session,
                "Acme",
                "workday",
                "https://acme.wd5.myworkdayjobs.com/Careers",
                throttle=throttle,
                global_semaphore=sem,
                max_retries=1,
            ))

        self.assertEqual(calls, 2)
        self.assertEqual(len(jobs), 1)
        self.assertNotIn("acme.wd5.myworkdayjobs.com", throttle.get_metrics()["consecutive_failures"])


if __name__ == "__main__":
    unittest.main()
