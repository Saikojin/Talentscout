import asyncio
import inspect
import random
from contextlib import nullcontext
import aiohttp
from scripts.ats_adapters import (
    ashby,
    bamboohr,
    breezy,
    greenhouse,
    jobvite,
    join,
    lever,
    personio,
    recruitee,
    smartrecruiters,
    teamtailor,
    workable,
    workday,
)

ADAPTERS = {
    "greenhouse": greenhouse,
    "lever": lever,
    "ashby": ashby,
    "workable": workable,
    "smartrecruiters": smartrecruiters,
    "workday": workday,
    "teamtailor": teamtailor,
    "recruitee": recruitee,
    "bamboohr": bamboohr,
    "breezy": breezy,
    "jobvite": jobvite,
    "join": join,
    "personio": personio,
}


async def route_company(
    session,
    company_name,
    ats_type,
    ats_url,
    throttle=None,
    max_pages: int = 5,
    should_fetch_detail=None,
    global_semaphore=None,
    max_retries: int = 1,
):
    adapter = ADAPTERS.get(ats_type.lower()) if ats_type else None
    if not adapter:
        return []

    target_url = ats_url or f"https://{ats_type.lower()}.local"
    fn = adapter.fetch_jobs
    sig = inspect.signature(fn)
    kwargs = {}
    if "max_pages" in sig.parameters:
        kwargs["max_pages"] = max_pages
    if "should_fetch_detail" in sig.parameters:
        kwargs["should_fetch_detail"] = should_fetch_detail

    attempts = max(1, int(max_retries) + 1)
    for attempt in range(attempts):
        if throttle is not None:
            in_cd, _, _ = throttle.is_in_cooldown(target_url)
            if in_cd:
                return []

        sem_cm = global_semaphore if global_semaphore is not None else nullcontext()
        async with sem_cm:
            acquired = False
            if throttle is not None:
                acquired = await throttle.acquire(target_url)
                if not acquired:
                    return []

            try:
                res = await fn(session, company_name, ats_url, **kwargs)
                if throttle is not None:
                    throttle.record_success(target_url)
                return res
            except (asyncio.TimeoutError, aiohttp.ClientError) as e:
                print(f"[!] Transient error executing adapter for {company_name} ({ats_type}): {e}")
                if throttle is not None:
                    throttle.record_failure(target_url, reason=f"ATS adapter error: {type(e).__name__}")
                    in_cd, _, _ = throttle.is_in_cooldown(target_url)
                    if in_cd:
                        return []
                if attempt + 1 < attempts:
                    backoff = min(1.5 * (2 ** attempt) + random.uniform(0.25, 0.75), 10.0)
                else:
                    return []
            except Exception as e:
                print(f"[!] Error executing adapter for {company_name} ({ats_type}): {e}")
                if throttle is not None:
                    throttle.record_failure(target_url, reason=f"ATS adapter error: {type(e).__name__}")
                return []
            finally:
                if throttle is not None and acquired:
                    throttle.release(target_url)

        await asyncio.sleep(backoff)

    return []
