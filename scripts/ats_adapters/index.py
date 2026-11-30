import inspect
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
):
    adapter = ADAPTERS.get(ats_type.lower()) if ats_type else None
    if not adapter:
        return []

    target_url = ats_url or f"https://{ats_type.lower()}.local"
    acquired = False
    if throttle is not None:
        acquired = await throttle.acquire(target_url)
        if not acquired:
            return []

    try:
        fn = adapter.fetch_jobs
        sig = inspect.signature(fn)
        kwargs = {}
        if "max_pages" in sig.parameters:
            kwargs["max_pages"] = max_pages
        if "should_fetch_detail" in sig.parameters:
            kwargs["should_fetch_detail"] = should_fetch_detail
        return await fn(session, company_name, ats_url, **kwargs)
    except Exception as e:
        print(f"[!] Error executing adapter for {company_name} ({ats_type}): {e}")
        return []
    finally:
        if throttle is not None and acquired:
            throttle.release(target_url)
