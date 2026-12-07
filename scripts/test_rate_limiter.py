import unittest
import asyncio
import time
from scripts.rate_limiter import (
    DomainThrottle,
    normalize_domain,
    DEFAULT_POLICIES,
)

class TestRateLimiter(unittest.TestCase):
    def setUp(self):
        self.throttle = DomainThrottle()

    def test_normalize_domain(self):
        self.assertEqual(normalize_domain("https://www.linkedin.com/jobs/search?q=QA"), "linkedin.com")
        self.assertEqual(normalize_domain("https://ca.linkedin.com/jobs/view/123"), "linkedin.com")
        self.assertEqual(normalize_domain("https://indeed.com/jobs"), "indeed.com")
        self.assertEqual(normalize_domain("LinkedIn"), "linkedin.com")
        self.assertEqual(normalize_domain("Dice"), "dice.com")
        self.assertEqual(normalize_domain("https://example.org/careers"), "example.org")

    def test_default_policies_exist(self):
        self.assertIn("linkedin.com", DEFAULT_POLICIES)
        self.assertEqual(DEFAULT_POLICIES["linkedin.com"]["max_concurrency"], 1)
        self.assertGreaterEqual(DEFAULT_POLICIES["linkedin.com"]["min_delay"], 2.0)
        self.assertEqual(DEFAULT_POLICIES["linkedin.com"]["cooldown"], 300)

    def test_circuit_breaker_tripping_and_recovery(self):
        domain = "linkedin.com"
        in_cb, remaining, reason = self.throttle.is_in_cooldown(domain)
        self.assertFalse(in_cb)

        # Trip for 0.2 seconds
        self.throttle.trip_circuit_breaker(domain, reason="HTTP 429 Test", cooldown_seconds=0.2)
        in_cb, remaining, reason = self.throttle.is_in_cooldown(domain)
        self.assertTrue(in_cb)
        self.assertGreater(remaining, 0.0)
        self.assertEqual(reason, "HTTP 429 Test")

        # Sleep and verify recovery
        time.sleep(0.25)
        in_cb, remaining, reason = self.throttle.is_in_cooldown(domain)
        self.assertFalse(in_cb)
        self.assertEqual(remaining, 0.0)

    def test_acquire_skips_when_in_cooldown(self):
        async def run_test():
            domain = "https://www.linkedin.com/jobs"
            self.throttle.trip_circuit_breaker(domain, reason="HTTP 429", cooldown_seconds=60)
            
            acquired = await self.throttle.acquire(domain)
            self.assertFalse(acquired)
            self.assertEqual(self.throttle.get_metrics()["skipped_counts"]["linkedin.com"], 1)

        asyncio.run(run_test())

    def test_acquire_and_release_flow(self):
        async def run_test():
            # Use small custom policy for fast testing
            fast_policies = {
                "fast.com": {"max_concurrency": 1, "min_delay": 0.05, "max_delay": 0.1, "cooldown": 5}
            }
            throttle = DomainThrottle(custom_policies=fast_policies)
            domain = "https://fast.com/jobs"

            t0 = time.time()
            acq1 = await throttle.acquire(domain)
            self.assertTrue(acq1)
            throttle.release(domain)

            acq2 = await throttle.acquire(domain)
            self.assertTrue(acq2)
            throttle.release(domain)
            t1 = time.time()

            # Second acquire should have respected the min_delay
            self.assertGreaterEqual(t1 - t0, 0.05)

        asyncio.run(run_test())

    def test_guard_context_manager(self):
        async def run_test():
            fast_policies = {
                "test.com": {"max_concurrency": 1, "min_delay": 0.01, "max_delay": 0.02, "cooldown": 5}
            }
            throttle = DomainThrottle(custom_policies=fast_policies)
            
            executed = False
            async with throttle.guard("https://test.com/careers") as allowed:
                self.assertTrue(allowed)
                executed = True

            self.assertTrue(executed)

        asyncio.run(run_test())

    def test_adaptive_backoff_escalation_and_reset(self):
        fast_policies = {
            "retryhost.com": {
                "max_concurrency": 1,
                "min_delay": 0.1,
                "max_delay": 0.1,
                "cooldown": 20,
                "failure_threshold": 3,
                "max_backoff_multiplier": 8.0,
                "max_delay_cap": 2.0,
            }
        }
        throttle = DomainThrottle(custom_policies=fast_policies)
        url = "https://retryhost.com/jobs"

        # Failure 1 -> multiplier 2x, no trip yet
        tripped1, delay1 = throttle.record_failure(url, "Timeout")
        self.assertFalse(tripped1)
        self.assertAlmostEqual(delay1, 0.2, places=2)
        self.assertEqual(throttle.get_metrics()["consecutive_failures"]["retryhost.com"], 1)
        self.assertEqual(throttle.get_metrics()["backoff_multipliers"]["retryhost.com"], 2.0)

        # Failure 2 -> multiplier 4x, still below threshold 3
        tripped2, delay2 = throttle.record_failure(url, "Timeout")
        self.assertFalse(tripped2)
        self.assertAlmostEqual(delay2, 0.4, places=2)

        # Success resets failures and multiplier
        throttle.record_success(url)
        self.assertNotIn("retryhost.com", throttle.get_metrics()["consecutive_failures"])
        self.assertNotIn("retryhost.com", throttle.get_metrics()["backoff_multipliers"])

        # 3 consecutive failures trip circuit breaker; second trip escalates cooldown (20s -> 40s)
        throttle.record_failure(url, "Timeout")
        throttle.record_failure(url, "Timeout")
        tripped3, cd1 = throttle.record_failure(url, "Timeout")
        self.assertTrue(tripped3)
        self.assertEqual(cd1, 20.0)
        in_cb, _, _ = throttle.is_in_cooldown(url)
        self.assertTrue(in_cb)

        # Clear first cooldown and trip again -> escalated to 40s
        throttle._circuit_breakers.clear()
        throttle.record_failure(url, "Timeout")
        throttle.record_failure(url, "Timeout")
        tripped4, cd2 = throttle.record_failure(url, "Timeout")
        self.assertTrue(tripped4)
        self.assertEqual(cd2, 40.0)

    def test_acquire_rechecks_cooldown_after_semaphore_wait(self):
        async def run_test():
            throttle = DomainThrottle({
                "slow.com": {"max_concurrency": 1, "min_delay": 0.0, "max_delay": 0.0, "cooldown": 60}
            })
            url = "https://slow.com/jobs"
            self.assertTrue(await throttle.acquire(url))

            async def trip_and_release():
                await asyncio.sleep(0.05)
                throttle.trip_circuit_breaker(url, "HTTP 429", cooldown_seconds=60)
                throttle.release(url)

            releaser = asyncio.create_task(trip_and_release())
            acquired2 = await throttle.acquire(url)
            await releaser
            self.assertFalse(acquired2)
            self.assertEqual(throttle.get_metrics()["skipped_counts"]["slow.com"], 1)

        asyncio.run(run_test())

if __name__ == "__main__":
    unittest.main()
