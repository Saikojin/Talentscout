import asyncio
import html
import re
import urllib.parse

_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html(raw_html: str) -> str:
    if not raw_html:
        return ""
    text = _TAG_RE.sub(" ", raw_html)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


async def _fetch_posting_detail(session, slug: str, posting_id: str, timeout: int = 25) -> str:
    if not slug or not posting_id:
        return ""
    detail_url = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings/{posting_id}"
    try:
        async with session.get(detail_url, timeout=timeout) as resp:
            if resp.status != 200:
                return ""
            data = await resp.json()
            sections = (data.get("jobAd") or {}).get("sections") or {}
            parts = []
            for key in ("companyDescription", "jobDescription", "qualifications", "additionalInformation"):
                sec = sections.get(key)
                if isinstance(sec, dict) and sec.get("text"):
                    parts.append(_strip_html(sec["text"]))
            return "\n\n".join(p for p in parts if p)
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
    Fetch postings from SmartRecruiters public API with pagination (pages 1..max_pages)
    and optional JSON job-ad description retrieval.
    """
    parsed = urllib.parse.urlparse(ats_url or "")
    parts = [p for p in parsed.path.strip("/").split("/") if p]
    if not parts:
        return []
    slug = parts[0]

    results = []
    seen_ids = set()

    for page_idx in range(max(1, int(max_pages))):
        offset = page_idx * page_size
        api_url = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit={page_size}&offset={offset}"
        try:
            async with session.get(api_url, timeout=timeout) as resp:
                if resp.status != 200:
                    break
                data = await resp.json()
        except Exception:
            break

        jobs = data.get("content") or []
        if not jobs:
            break

        for j in jobs:
            pid = j.get("id")
            if not pid or pid in seen_ids:
                continue
            seen_ids.add(pid)

            loc_obj = j.get("location", {}) or {}
            city = loc_obj.get("city", "")
            region = loc_obj.get("region", "")
            country = loc_obj.get("country", "")
            is_remote = loc_obj.get("remote", False)

            loc_parts = [p for p in [city, region, country] if p]
            loc_str = ", ".join(loc_parts)
            if is_remote:
                loc_str = f"Remote, {loc_str}" if loc_str else "Remote"
            elif not loc_str:
                loc_str = "Remote"

            job_item = {
                "title": j.get("name", ""),
                "company": company_name,
                "url": f"https://jobs.smartrecruiters.com/{slug}/{pid}",
                "location": loc_str,
                "country": country.upper() if isinstance(country, str) and country else None,
                "description": "",
            }

            if fetch_descriptions:
                allow_detail = True if should_fetch_detail is None else bool(should_fetch_detail(job_item))
                if allow_detail:
                    job_item["description"] = await _fetch_posting_detail(session, slug, str(pid), timeout=timeout)
                    if detail_delay > 0:
                        await asyncio.sleep(detail_delay)

            results.append(job_item)

        if len(jobs) < page_size:
            break
        if detail_delay > 0:
            await asyncio.sleep(detail_delay)

    return results
