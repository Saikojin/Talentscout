import asyncio
import html
import re
import urllib.parse

_LOCALE_SEGMENT_RE = re.compile(r"^[a-z]{2}(?:-[A-Za-z]{2,4})?$")
_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html(raw_html: str) -> str:
    if not raw_html:
        return ""
    text = _TAG_RE.sub(" ", raw_html)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _extract_workday_tenant_and_board(ats_url: str):
    parsed = urllib.parse.urlparse(ats_url or "")
    tenant_host = (parsed.netloc or "").lower().strip()
    if "myworkdayjobs.com" not in tenant_host:
        return None, None, None
    tenant = tenant_host.split(".")[0]
    parts = [p for p in parsed.path.strip("/").split("/") if p]
    # Skip leading locale segment like "en-US"
    if parts and _LOCALE_SEGMENT_RE.match(parts[0]):
        parts = parts[1:]
    board_name = parts[0] if parts else "External"
    if board_name.lower() in ("search", "jobs", "job"):
        board_name = "External"
    return tenant_host, tenant, board_name


async def _fetch_detail_text(session, tenant_host: str, tenant: str, board_name: str, external_path: str, timeout: int = 25) -> str:
    if not external_path:
        return ""
    ext = external_path if external_path.startswith("/") else f"/{external_path}"
    detail_url = f"https://{tenant_host}/wday/cxs/{tenant}/{board_name}{ext}"
    headers = {"Accept": "application/json"}
    try:
        async with session.get(detail_url, headers=headers, timeout=timeout) as resp:
            if resp.status != 200:
                return ""
            data = await resp.json()
            info = data.get("jobPostingInfo") or {}
            raw_desc = info.get("jobDescription") or data.get("description") or ""
            return _strip_html(raw_desc)
    except Exception:
        return ""


async def fetch_jobs(
    session,
    company_name,
    ats_url,
    max_pages: int = 5,
    page_size: int = 20,
    fetch_descriptions: bool = True,
    should_fetch_detail=None,
    detail_delay: float = 0.25,
    timeout: int = 25,
):
    """
    Fetch jobs from Workday's CXS JSON API with multi-page pagination (pages 1..max_pages)
    and optional inline JSON description fetching to avoid slow Playwright JD scrapes.
    """
    tenant_host, tenant, board_name = _extract_workday_tenant_and_board(ats_url)
    if not tenant_host:
        return []

    candidate_endpoints = [
        f"https://{tenant_host}/wday/cxs/{tenant}/{board_name}/jobs",
        f"https://{tenant_host}/wday/cxs/v1/{tenant}/jobs",
    ]
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
    }

    active_endpoint = None
    results = []
    seen_urls = set()
    total_available = None

    for page_idx in range(max(1, int(max_pages))):
        offset = page_idx * page_size
        if total_available is not None and offset >= total_available:
            break

        payload = {
            "appliedFacets": {},
            "limit": page_size,
            "offset": offset,
            "searchText": "",
        }

        page_data = None
        endpoints_to_try = [active_endpoint] if active_endpoint else candidate_endpoints
        for ep in endpoints_to_try:
            try:
                async with session.post(ep, json=payload, headers=headers, timeout=timeout) as resp:
                    if resp.status == 200:
                        page_data = await resp.json()
                        active_endpoint = ep
                        break
            except Exception:
                continue

        if not page_data:
            break

        if total_available is None and isinstance(page_data.get("total"), int):
            total_available = page_data["total"]

        postings = page_data.get("jobPostings") or []
        if not postings:
            break

        for j in postings:
            ext_path = j.get("externalPath") or ""
            job_url = f"https://{tenant_host}{ext_path}" if ext_path.startswith("/") else f"https://{tenant_host}/{ext_path}"
            if not ext_path or job_url in seen_urls:
                continue
            seen_urls.add(job_url)

            loc = j.get("locationsText") or "Remote"
            country = j.get("country")
            job_item = {
                "title": j.get("title", ""),
                "company": company_name,
                "url": job_url,
                "location": loc,
                "country": country.upper() if isinstance(country, str) and country else None,
                "description": "",
            }

            if fetch_descriptions:
                allow_detail = True if should_fetch_detail is None else bool(should_fetch_detail(job_item))
                if allow_detail:
                    job_item["description"] = await _fetch_detail_text(
                        session, tenant_host, tenant, board_name, ext_path, timeout=timeout
                    )
                    if detail_delay > 0:
                        await asyncio.sleep(detail_delay)

            results.append(job_item)

        if len(postings) < page_size:
            break
        if detail_delay > 0:
            await asyncio.sleep(detail_delay)

    return results
