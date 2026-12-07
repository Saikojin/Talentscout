"""
Single-Domain Thorough Incremental Crawler Engine for TalentScout.

Crawls strictly ONE domain at a time with 1-tab concurrency, generous navigation/JD
timeouts, pages 1..max_pages (default 5) with smart early-stop, immediate per-domain
JD scoring & SQLite persistence, and mid-domain cursor checkpointing when a soft slice
time budget is reached.
"""
import asyncio
import datetime
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from scripts.ats_adapters.index import route_company
from scripts.browser_stealth import create_stealth_context
from scripts.database import (
    _normalize_queue_domain,
    checkpoint_domain_cursor,
    claim_next_domain,
    complete_domain,
    defer_domain_with_backoff,
    get_24h_coverage_summary,
    get_all_companies,
    get_all_search_configs,
    is_duplicate,
    sync_crawl_domains,
    update_domain_cursor_progress,
)
from scripts.profile import get_active_profile
from scripts.rate_limiter import DomainThrottle
from scripts.scour_telemetry import ScourTelemetry


# Strictly 1-tab polite pacing per domain for thorough incremental crawling
THOROUGH_POLICIES: Dict[str, Dict[str, Any]] = {
    "linkedin.com": {"max_concurrency": 1, "min_delay": 3.0, "max_delay": 5.0, "cooldown": 300},
    "indeed.com": {"max_concurrency": 1, "min_delay": 2.5, "max_delay": 4.5, "cooldown": 300},
    "glassdoor.com": {"max_concurrency": 1, "min_delay": 2.5, "max_delay": 4.5, "cooldown": 300},
    "ziprecruiter.com": {"max_concurrency": 1, "min_delay": 2.5, "max_delay": 4.0, "cooldown": 300},
    "DEFAULT": {"max_concurrency": 1, "min_delay": 1.5, "max_delay": 3.0, "cooldown": 120},
}

ATS_API_POLICIES: Dict[str, Dict[str, Any]] = {
    "DEFAULT": {"max_concurrency": 1, "min_delay": 0.35, "max_delay": 0.75, "cooldown": 180},
}

MODE_ALLOWED_KINDS = {
    "full": ["ats_host", "job_board", "direct_company"],
    "fast": ["ats_host", "job_board"],
    "ats-only": ["ats_host"],
}


def _log(msg: str) -> None:
    print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] {msg}")


def _load_selectors_map(config_file: str = "site_selectors.json") -> dict:
    if os.path.exists(config_file):
        try:
            with open(config_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}
    return {}


def _merge_selectors(search_configs: List[dict], selectors_cache: dict) -> List[dict]:
    merged = []
    for cfg in search_configs:
        item = dict(cfg)
        sname = item.get("site_name")
        if sname and sname in selectors_cache and isinstance(selectors_cache[sname], dict):
            for k, v in selectors_cache[sname].items():
                if k not in item or item[k] is None or item[k] == "":
                    item[k] = v
        merged.append(item)
    return merged


def _build_pre_detail_checker(active_profile: dict, processed_urls: set):
    from scripts.auto_scour import is_non_job_url, pre_filter_job_before_jd

    def _should_fetch(job: dict) -> bool:
        url = (job.get("url") or "").strip()
        if not url or url in processed_urls or is_non_job_url(url):
            return False
        if is_duplicate(url, job.get("title"), job.get("company")):
            return False
        if pre_filter_job_before_jd(job, active_profile):
            return False
        return True

    return _should_fetch


async def _crawl_ats_host_domain(
    domain_row: dict,
    context,
    companies: List[dict],
    blacklist_set: set,
    telemetry: ScourTelemetry,
    ats_throttle: DomainThrottle,
    browser_throttle: DomainThrottle,
    processed_urls: set,
    max_pages: int = 5,
    jd_timeout_sec: float = 45.0,
    dry_run: bool = False,
    deadline: Optional[float] = None,
) -> dict:
    import aiohttp
    from scripts.auto_scour import is_blacklisted, process_discovered_job

    ats_type = domain_row["domain"].lower()
    cursor = dict(domain_row.get("cursor") or {})
    last_cid = int(cursor.get("last_company_id", 0))

    matching = [
        c for c in companies
        if (c.get("ats_type") or "").strip().lower() == ats_type
        and not is_blacklisted(c.get("ats_url") or c.get("careers_url") or "", c.get("name", ""), blacklist_set)
    ]
    matching.sort(key=lambda c: int(c.get("id") or 0))

    pending = [c for c in matching if int(c.get("id") or 0) > last_cid]
    _log(f"[*] [ATS] {domain_row['domain_key']}: {len(pending)}/{len(matching)} companies remaining (after id={last_cid}).")

    active_profile = get_active_profile()
    pre_detail_check = _build_pre_detail_checker(active_profile, processed_urls)
    one_tab_sem = asyncio.Semaphore(1)

    t0 = time.monotonic()
    last_cursor_save = t0
    discovered = 0
    passed = 0
    blocks_before = len(telemetry.blocks)
    processed_companies = 0
    last_done_id = last_cid
    checkpointed = False
    results = []

    async with aiohttp.ClientSession(headers={"User-Agent": "Mozilla/5.0"}) as session:
        for comp in pending:
            if deadline is not None and processed_companies > 0 and time.monotonic() >= deadline:
                checkpointed = True
                break

            cid = int(comp.get("id") or 0)
            cname = comp.get("name", "Unknown")
            aurl = comp.get("ats_url") or comp.get("careers_url") or ""

            try:
                jobs = await route_company(
                    session,
                    cname,
                    ats_type,
                    aurl,
                    throttle=ats_throttle,
                    max_pages=max_pages,
                    should_fetch_detail=pre_detail_check,
                )
            except Exception as e:
                telemetry.record_block(cname, aurl, "ATS API Error", str(e)[:100])
                jobs = []

            hit_inner_deadline = False
            for job in jobs:
                if deadline is not None and (processed_companies > 0 or discovered > 0) and time.monotonic() >= deadline:
                    checkpointed = True
                    hit_inner_deadline = True
                    break
                job["site"] = cname
                job["priority"] = 0
                discovered += 1
                res = await process_discovered_job(
                    context,
                    job,
                    one_tab_sem,
                    processed_urls,
                    blacklist_set=blacklist_set,
                    telemetry=telemetry,
                    dry_run=dry_run,
                    throttle=browser_throttle,
                    jd_timeout_sec=jd_timeout_sec,
                )
                if res:
                    results.append(res)
                    if not (res.get("filter_results") or {}).get("is_disqualified"):
                        passed += 1

            if hit_inner_deadline:
                break

            last_done_id = cid
            processed_companies += 1
            now_mono = time.monotonic()
            if not dry_run and (processed_companies % 10 == 0 or (now_mono - last_cursor_save) >= 30.0):
                update_domain_cursor_progress(domain_row["domain_key"], {"last_company_id": last_done_id})
                last_cursor_save = now_mono

    elapsed = time.monotonic() - t0
    block_delta = len(telemetry.blocks) - blocks_before
    return {
        "outcome": "checkpointed" if checkpointed else "completed",
        "cursor": {"last_company_id": last_done_id} if checkpointed else None,
        "duration_sec": round(elapsed, 2),
        "discovered": discovered,
        "passed": passed,
        "blocks": block_delta,
        "units_processed": processed_companies,
        "units_total": len(matching),
        "results": results,
        "error": None,
    }


async def _crawl_job_board_domain(
    domain_row: dict,
    context,
    search_configs: List[dict],
    blacklist_set: set,
    telemetry: ScourTelemetry,
    throttle: DomainThrottle,
    processed_urls: set,
    max_pages: int = 5,
    nav_timeout_ms: int = 60000,
    jd_timeout_sec: float = 45.0,
    dry_run: bool = False,
    deadline: Optional[float] = None,
) -> dict:
    from scripts.auto_scour import deduplicate_site_queries, process_discovered_job, scrape_site

    target_dom = domain_row["domain"].lower()
    matching_configs = [
        cfg for cfg in search_configs
        if _normalize_queue_domain(cfg.get("search_url") or cfg.get("url") or "") == target_dom
    ]
    matching_configs.sort(key=lambda c: int(c.get("id") or 0))

    # Build flat deduplicated (config, search_term, location) steps
    steps = []
    for cfg in matching_configs:
        pairs = deduplicate_site_queries(cfg, cfg.get("search_terms"), cfg.get("locations"))
        for term, loc in pairs:
            steps.append((cfg, term, loc))

    cursor = dict(domain_row.get("cursor") or {})
    start_step = int(cursor.get("step_index", 0))
    start_page = int(cursor.get("next_page", 1))
    _log(
        f"[*] [BOARD] {domain_row['domain_key']} ({domain_row['display_name']}): "
        f"{len(steps)} unique queries x up to {max_pages} pages (resume step={start_step}, page={start_page})."
    )

    one_tab_sem = asyncio.Semaphore(1)
    t0 = time.monotonic()
    discovered = 0
    passed = 0
    pages_crawled = 0
    blocks_before = len(telemetry.blocks)
    checkpointed = False
    next_cursor = None
    blocked_reason = None
    results = []

    for step_idx in range(start_step, len(steps)):
        cfg, term, loc = steps[step_idx]
        site_name = cfg.get("site_name") or domain_row["display_name"]
        site_url = cfg.get("search_url") or ""
        first_p = start_page if step_idx == start_step else 1

        for page_num in range(first_p, max_pages + 1):
            if deadline is not None and pages_crawled > 0 and time.monotonic() >= deadline:
                checkpointed = True
                next_cursor = {"step_index": step_idx, "next_page": page_num}
                break

            # Stop immediately if the domain tripped a rate-limit circuit breaker
            in_cd, rem, reason = throttle.is_in_cooldown(site_url or target_dom)
            if in_cd:
                blocked_reason = f"Circuit breaker tripped: {reason} ({rem:.0f}s cooldown)"
                break

            page_blocks_before = len(telemetry.blocks)
            jobs = await scrape_site(
                context,
                site_name,
                cfg,
                cfg,
                term,
                loc,
                one_tab_sem,
                telemetry=telemetry,
                target_page=page_num,
                skip_page_one=False,
                detect_pages_only=False,
                throttle=throttle,
                nav_timeout_ms=nav_timeout_ms,
            )
            pages_crawled += 1

            # Check if circuit breaker tripped during this page
            in_cd, rem, reason = throttle.is_in_cooldown(site_url or target_dom)
            if in_cd:
                blocked_reason = f"Rate limited: {reason}"
                break

            # Process and commit this page's jobs immediately so progress is durable
            hit_inner_deadline = False
            for job_idx, job in enumerate(jobs):
                if deadline is not None and (pages_crawled > 1 or job_idx > 0) and time.monotonic() >= deadline:
                    checkpointed = True
                    next_cursor = {"step_index": step_idx, "next_page": page_num}
                    hit_inner_deadline = True
                    break
                job["site"] = site_name
                discovered += 1
                res = await process_discovered_job(
                    context,
                    job,
                    one_tab_sem,
                    processed_urls,
                    blacklist_set=blacklist_set,
                    telemetry=telemetry,
                    dry_run=dry_run,
                    throttle=throttle,
                    jd_timeout_sec=jd_timeout_sec,
                )
                if res:
                    results.append(res)
                    if not (res.get("filter_results") or {}).get("is_disqualified"):
                        passed += 1

            if hit_inner_deadline:
                break

            if not dry_run:
                update_domain_cursor_progress(
                    domain_row["domain_key"],
                    {"step_index": step_idx, "next_page": page_num + 1},
                )

            # Smart early stop for pagination: 0 cards on this page OR reached detected page_count
            if not jobs:
                # If the page itself hit a hard block (403/Cloudflare/DNS) on page 1, check whether domain is dead
                new_blocks = telemetry.blocks[page_blocks_before:]
                if new_blocks and page_num == 1 and step_idx == 0 and any(
                    b.get("block_type") in ("DNS / Unreachable", "Cloudflare Challenge", "CAPTCHA / Bot Shield", "Login Wall")
                    for b in new_blocks
                ):
                    blocked_reason = f"{new_blocks[-1].get('block_type')}: {new_blocks[-1].get('details', '')}"
                if not dry_run and not blocked_reason:
                    update_domain_cursor_progress(
                        domain_row["domain_key"],
                        {"step_index": step_idx + 1, "next_page": 1},
                    )
                break

            detected_info = telemetry.page_counts.get(site_name) or {}
            detected_pages = detected_info.get("page_count")
            if isinstance(detected_pages, int) and detected_pages > 0 and page_num >= detected_pages:
                if not dry_run:
                    update_domain_cursor_progress(
                        domain_row["domain_key"],
                        {"step_index": step_idx + 1, "next_page": 1},
                    )
                break
        else:
            if not dry_run and not checkpointed and not blocked_reason:
                update_domain_cursor_progress(
                    domain_row["domain_key"],
                    {"step_index": step_idx + 1, "next_page": 1},
                )

        if checkpointed or blocked_reason:
            break

    elapsed = time.monotonic() - t0
    block_delta = len(telemetry.blocks) - blocks_before

    if blocked_reason:
        outcome = "blocked"
        error = blocked_reason
    elif checkpointed:
        outcome = "checkpointed"
        error = None
    elif discovered == 0 and block_delta > 0 and len(steps) > 0:
        last_blk = telemetry.blocks[-1] if telemetry.blocks else {}
        outcome = "blocked"
        error = f"{last_blk.get('block_type', 'Blocked')}: {last_blk.get('details', '')}".strip(": ")
    else:
        outcome = "completed"
        error = None

    return {
        "outcome": outcome,
        "cursor": next_cursor,
        "duration_sec": round(elapsed, 2),
        "discovered": discovered,
        "passed": passed,
        "blocks": block_delta,
        "units_processed": pages_crawled,
        "units_total": len(steps) * max_pages,
        "results": results,
        "error": error,
    }


async def _crawl_direct_company_domain(
    domain_row: dict,
    context,
    companies: List[dict],
    blacklist_set: set,
    telemetry: ScourTelemetry,
    throttle: DomainThrottle,
    processed_urls: set,
    nav_timeout_ms: int = 60000,
    jd_timeout_sec: float = 45.0,
    dry_run: bool = False,
    deadline: Optional[float] = None,
) -> dict:
    from scripts.auto_scour import is_blacklisted, process_discovered_job, scrape_company

    target_dom = domain_row["domain"].lower()
    cursor = dict(domain_row.get("cursor") or {})
    last_cid = int(cursor.get("last_company_id", 0))

    known_ats = {
        "greenhouse", "lever", "ashby", "workable", "smartrecruiters", "workday",
        "teamtailor", "recruitee", "bamboohr", "breezy", "jobvite", "join", "personio",
    }
    matching = [
        c for c in companies
        if (c.get("ats_type") or "").strip().lower() not in known_ats
        and _normalize_queue_domain(c.get("careers_url") or "") == target_dom
        and not is_blacklisted(c.get("careers_url") or "", c.get("name", ""), blacklist_set)
    ]
    matching.sort(key=lambda c: int(c.get("id") or 0))
    pending = [c for c in matching if int(c.get("id") or 0) > last_cid]
    _log(f"[*] [DIRECT] {domain_row['domain_key']} ({domain_row['display_name']}): {len(pending)}/{len(matching)} career URLs remaining.")

    one_tab_sem = asyncio.Semaphore(1)
    t0 = time.monotonic()
    discovered = 0
    passed = 0
    blocks_before = len(telemetry.blocks)
    processed_companies = 0
    last_done_id = last_cid
    checkpointed = False
    blocked_reason = None
    results = []
    op_timeout = max(60.0, (nav_timeout_ms / 1000.0) + 30.0)

    for comp in pending:
        if deadline is not None and processed_companies > 0 and time.monotonic() >= deadline:
            checkpointed = True
            break

        curl = comp.get("careers_url") or ""
        in_cd, rem, reason = throttle.is_in_cooldown(curl or target_dom)
        if in_cd:
            blocked_reason = f"Rate limited: {reason} ({rem:.0f}s cooldown)"
            break

        jobs = await scrape_company(
            context,
            comp,
            one_tab_sem,
            blacklist_set=blacklist_set,
            telemetry=telemetry,
            throttle=throttle,
            nav_timeout_ms=nav_timeout_ms,
            op_timeout_sec=op_timeout,
        )

        in_cd, rem, reason = throttle.is_in_cooldown(curl or target_dom)
        if in_cd:
            blocked_reason = f"Rate limited: {reason}"
            break

        hit_inner_deadline = False
        for job in jobs:
            if deadline is not None and (processed_companies > 0 or discovered > 0) and time.monotonic() >= deadline:
                checkpointed = True
                hit_inner_deadline = True
                break
            job["site"] = comp.get("name", target_dom)
            discovered += 1
            res = await process_discovered_job(
                context,
                job,
                one_tab_sem,
                processed_urls,
                blacklist_set=blacklist_set,
                telemetry=telemetry,
                dry_run=dry_run,
                throttle=throttle,
                jd_timeout_sec=jd_timeout_sec,
            )
            if res:
                results.append(res)
                if not (res.get("filter_results") or {}).get("is_disqualified"):
                    passed += 1

        if hit_inner_deadline:
            break

        last_done_id = int(comp.get("id") or 0)
        processed_companies += 1
        if not dry_run:
            update_domain_cursor_progress(domain_row["domain_key"], {"last_company_id": last_done_id})

    elapsed = time.monotonic() - t0
    block_delta = len(telemetry.blocks) - blocks_before

    if blocked_reason:
        outcome = "blocked"
        error = blocked_reason
    elif checkpointed:
        outcome = "checkpointed"
        error = None
    elif discovered == 0 and block_delta > 0 and len(pending) > 0:
        last_blk = telemetry.blocks[-1] if telemetry.blocks else {}
        outcome = "blocked"
        error = f"{last_blk.get('block_type', 'Blocked')}: {last_blk.get('details', '')}".strip(": ")
    else:
        outcome = "completed"
        error = None

    return {
        "outcome": outcome,
        "cursor": {"last_company_id": last_done_id} if checkpointed else None,
        "duration_sec": round(elapsed, 2),
        "discovered": discovered,
        "passed": passed,
        "blocks": block_delta,
        "units_processed": processed_companies,
        "units_total": len(matching),
        "results": results,
        "error": error,
    }


async def run_domain_queue_crawl(
    mode: str = "full",
    max_pages: int = 5,
    time_budget_min: float = 0.0,
    max_domains: int = 0,
    target_domain: Optional[str] = None,
    nav_timeout_sec: float = 60.0,
    jd_timeout_sec: float = 45.0,
    dry_run: bool = False,
    blacklist_set: Optional[set] = None,
    run_id: Optional[str] = None,
) -> dict:
    """
    Execute the stateful single-domain thorough incremental crawler loop.
    Claims 1 domain at a time from SQLite `crawl_domains`, crawls it 100% thoroughly
    (or checkpoints cleanly if soft `time_budget_min` expires mid-mega-domain), persists
    per-domain outcomes, and outputs per-domain diagnostics.
    """
    from playwright.async_api import async_playwright

    resolved_run_id = (
        run_id
        or os.environ.get("GITHUB_RUN_ID")
        or datetime.datetime.now(datetime.timezone.utc).strftime("local_%Y%m%d_%H%M%S")
    )
    bl = set(blacklist_set or set())
    allowed_kinds = MODE_ALLOWED_KINDS.get(mode, MODE_ALLOWED_KINDS["full"])
    deadline = (time.monotonic() + time_budget_min * 60.0) if (time_budget_min and time_budget_min > 0) else None
    nav_timeout_ms = int(max(15000, nav_timeout_sec * 1000))

    sync_info = sync_crawl_domains(blacklist_set=bl)
    _log(
        f"[*] Domain Queue synced (total={sync_info['total']}, newly_added={sync_info['inserted']}, "
        f"mode={mode}, max_pages={max_pages}, budget={time_budget_min:.1f}m, dry_run={dry_run})."
    )

    selectors_cache = _load_selectors_map()
    search_configs = _merge_selectors(get_all_search_configs(), selectors_cache)
    companies = get_all_companies()

    telemetry = ScourTelemetry()
    browser_throttle = DomainThrottle(custom_policies=THOROUGH_POLICIES)
    ats_throttle = DomainThrottle(custom_policies=ATS_API_POLICIES)
    processed_urls = set()
    all_results = []
    domain_reports = []
    dry_run_visited = set()

    browser = None
    context = None
    pw_cm = None

    async def _ensure_browser():
        nonlocal browser, context, pw_cm
        if context is None:
            pw_cm = async_playwright()
            p = await pw_cm.__aenter__()
            browser = await p.chromium.launch(headless=True)
            context = await create_stealth_context(browser)
        return context

    try:
        domains_attempted = 0
        while True:
            if max_domains and max_domains > 0 and domains_attempted >= max_domains:
                _log(f"[*] Reached --max-domains={max_domains}. Stopping slice.")
                break
            if deadline is not None and domains_attempted > 0 and time.monotonic() >= deadline:
                _log(f"[*] Soft time budget ({time_budget_min:.1f}m) reached between domains. Stopping slice cleanly.")
                break

            if dry_run:
                # Peek without mutating DB status in dry-run mode
                dom_row = _peek_next_domain_for_dry_run(allowed_kinds, target_domain, dry_run_visited)
            else:
                dom_row = claim_next_domain(allowed_kinds=allowed_kinds, target_domain=target_domain)

            if dom_row is None:
                _log("[*] No eligible domains due in queue right now. Slice complete.")
                break

            domains_attempted += 1
            dkey = dom_row["domain_key"]
            skind = dom_row["source_kind"]
            dry_run_visited.add(dkey)

            _log(f"\n==================== DOMAIN {domains_attempted}: {dkey} ({dom_row['display_name']}) ====================")

            if skind == "ats_host":
                ctx = context if mode == "ats-only" else await _ensure_browser()
                report = await _crawl_ats_host_domain(
                    dom_row,
                    ctx,
                    companies,
                    bl,
                    telemetry,
                    ats_throttle,
                    browser_throttle,
                    processed_urls,
                    max_pages=max_pages,
                    jd_timeout_sec=jd_timeout_sec,
                    dry_run=dry_run,
                    deadline=deadline,
                )
            elif skind == "job_board":
                ctx = await _ensure_browser()
                report = await _crawl_job_board_domain(
                    dom_row,
                    ctx,
                    search_configs,
                    bl,
                    telemetry,
                    browser_throttle,
                    processed_urls,
                    max_pages=max_pages,
                    nav_timeout_ms=nav_timeout_ms,
                    jd_timeout_sec=jd_timeout_sec,
                    dry_run=dry_run,
                    deadline=deadline,
                )
            else:
                ctx = await _ensure_browser()
                report = await _crawl_direct_company_domain(
                    dom_row,
                    ctx,
                    companies,
                    bl,
                    telemetry,
                    browser_throttle,
                    processed_urls,
                    nav_timeout_ms=nav_timeout_ms,
                    jd_timeout_sec=jd_timeout_sec,
                    dry_run=dry_run,
                    deadline=deadline,
                )

            telemetry.record_job_discovered(report["discovered"])
            telemetry.record_job_processed(len(report["results"]))
            all_results.extend(report["results"])

            outcome = report["outcome"]
            if not dry_run:
                if outcome == "checkpointed":
                    checkpoint_domain_cursor(
                        dkey,
                        report["cursor"],
                        duration_sec=report["duration_sec"],
                        discovered_count=report["discovered"],
                        passed_count=report["passed"],
                        block_count=report["blocks"],
                        run_id=resolved_run_id,
                    )
                elif outcome == "blocked":
                    defer_domain_with_backoff(
                        dkey,
                        report["error"] or "Blocked / zero yield",
                        duration_sec=report["duration_sec"],
                        block_count=max(1, report["blocks"]),
                        run_id=resolved_run_id,
                    )
                else:
                    complete_domain(
                        dkey,
                        duration_sec=report["duration_sec"],
                        discovered_count=report["discovered"],
                        passed_count=report["passed"],
                        block_count=report["blocks"],
                        run_id=resolved_run_id,
                    )

            summary_entry = {
                "domain_key": dkey,
                "display_name": dom_row["display_name"],
                "source_kind": skind,
                "outcome": outcome,
                "duration_sec": report["duration_sec"],
                "discovered": report["discovered"],
                "passed": report["passed"],
                "blocks": report["blocks"],
                "units_processed": report["units_processed"],
                "units_total": report["units_total"],
                "cursor": report["cursor"],
                "error": report["error"],
            }
            domain_reports.append(summary_entry)
            _log(
                f"[DOMAIN {outcome.upper()}] {dkey} | {report['duration_sec']:.1f}s | "
                f"units={report['units_processed']}/{report['units_total']} | "
                f"discovered={report['discovered']} | passed={report['passed']} | blocks={report['blocks']}"
                + (f" | error={report['error']}" if report["error"] else "")
            )

            # If a single explicit --domain was requested, stop once it finishes or checkpoints
            if target_domain:
                break
            # If this domain was checkpointed due to soft deadline, stop the slice now
            if outcome == "checkpointed":
                break
    finally:
        if browser is not None:
            try:
                await browser.close()
            except Exception:
                pass
        if pw_cm is not None:
            try:
                await pw_cm.__aexit__(None, None, None)
            except Exception:
                pass

    telemetry.record_throttle_metrics(browser_throttle.get_metrics())
    telemetry.print_summary()

    os.makedirs("logs", exist_ok=True)
    telemetry_payload = telemetry.to_dict() if hasattr(telemetry, "to_dict") else None
    telemetry.save_json("logs/scour_summary_latest.json")
    # Enrich scour_summary_latest.json with domain_reports and 24h coverage for diagnostics
    try:
        with open("logs/scour_summary_latest.json", "r", encoding="utf-8") as f:
            saved = json.load(f)
        saved["domain_reports"] = domain_reports
        saved["coverage_24h"] = get_24h_coverage_summary(24)
        with open("logs/scour_summary_latest.json", "w", encoding="utf-8") as f:
            json.dump(saved, f, indent=2)
    except Exception:
        pass

    with open("logs/auto_scour_results.json", "w", encoding="utf-8") as f:
        json.dump(all_results, f, indent=2)

    return {
        "run_id": resolved_run_id,
        "domains_processed": len(domain_reports),
        "domain_reports": domain_reports,
        "results_count": len(all_results),
        "coverage_24h": get_24h_coverage_summary(24),
    }


def _peek_next_domain_for_dry_run(allowed_kinds: List[str], target_domain: Optional[str], visited: set) -> Optional[dict]:
    """Read-only selector for --dry-run so SQLite `crawl_domains` state is never mutated."""
    import sqlite3
    from scripts.database import _utc_now_iso, create_connection

    conn = create_connection()
    if conn is None:
        return None
    try:
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        now_iso = _utc_now_iso()
        placeholders = ",".join("?" for _ in allowed_kinds)

        if target_domain:
            td = target_domain.strip().lower()
            cur.execute(f"""
                SELECT * FROM crawl_domains
                WHERE (LOWER(domain_key) = ? OR LOWER(domain) = ? OR LOWER(display_name) = ?)
                  AND source_kind IN ({placeholders})
                ORDER BY priority_tier ASC, domain_key ASC
            """, [td, _normalize_queue_domain(td), td] + list(allowed_kinds))
        else:
            cur.execute(f"""
                SELECT * FROM crawl_domains
                WHERE source_kind IN ({placeholders})
                  AND (status = 'in_progress' OR next_eligible_at IS NULL OR next_eligible_at <= ?)
                ORDER BY CASE WHEN status = 'in_progress' THEN 0 ELSE 1 END ASC,
                         COALESCE(total_completions, 0) ASC,
                         priority_tier ASC,
                         COALESCE(last_completed_at, '') ASC,
                         domain_key ASC
            """, list(allowed_kinds) + [now_iso])

        for row in cur.fetchall():
            d = dict(row)
            if d["domain_key"] in visited:
                continue
            try:
                d["cursor"] = json.loads(d["cursor_json"]) if d.get("cursor_json") else {}
            except Exception:
                d["cursor"] = {}
            return d
        return None
    finally:
        conn.close()
