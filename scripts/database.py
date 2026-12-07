import sqlite3
import os
import datetime
import re
from urllib.parse import urlparse, urlunparse, parse_qsl, urlencode

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "job_tracker.db")

_VOLATILE_QUERY_PARAMS = frozenset({
    "refid", "trackingid", "position", "pagenum", "ebp", "trk", "trkinfo",
    "currentjobid", "origin", "originalreferer", "midtoken", "midsig",
    "lipi", "lici", "f_tpr", "gclid", "fbclid", "gh_src", "lever-source",
    "lever-origin", "ashby_jid_source", "source", "src", "ref", "referrer",
})
_VOLATILE_QUERY_PREFIXES = ("utm_", "rx_")
_PLACEHOLDER_STRINGS = frozenset({"", "unknown", "unknown title", "unknown company", "n/a", "none"})


def canonicalize_job_url(url):
    """
    Normalize a job URL by stripping volatile tracking/session query parameters
    (e.g., LinkedIn refId/trackingId/position, utm_*, rx_*) and URL fragments while
    preserving meaningful job-identifying query parameters (e.g., jk, gh_jid, jobId).
    """
    if not url or not isinstance(url, str):
        return ""
    raw = url.strip()
    if not raw:
        return ""
    try:
        parsed = urlparse(raw)
    except Exception:
        return raw

    if not parsed.scheme or not parsed.netloc:
        return raw

    scheme = "https" if parsed.scheme.lower() in ("http", "https") else parsed.scheme.lower()
    netloc = parsed.netloc.lower().strip()
    path = parsed.path or ""
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")

    # LinkedIn job view URLs uniquely identify the posting in the path; all query params are tracking noise.
    if netloc.endswith("linkedin.com") and "/jobs/view/" in path.lower():
        query = ""
    else:
        kept = []
        for k, v in parse_qsl(parsed.query, keep_blank_values=False):
            kl = k.lower()
            if kl in _VOLATILE_QUERY_PARAMS or any(kl.startswith(p) for p in _VOLATILE_QUERY_PREFIXES):
                continue
            kept.append((k, v))
        kept.sort()
        query = urlencode(kept, doseq=True)

    return urlunparse((scheme, netloc, path, "", query, ""))


def _normalize_title_company(title, company):
    t = re.sub(r"\s+", " ", (title or "").strip()).lower()
    c = re.sub(r"\s+", " ", (company or "").strip()).lower()
    if t in _PLACEHOLDER_STRINGS or c in _PLACEHOLDER_STRINGS:
        return None
    return (t, c)


def _job_exists_on_cursor(cursor, url, title=None, company=None):
    """Check whether a job already exists in `jobs` (any status) by canonical URL or (title, company)."""
    raw_url = (url or "").strip()
    canon_url = canonicalize_job_url(raw_url)

    if raw_url:
        cursor.execute("SELECT 1 FROM jobs WHERE url = ? LIMIT 1", (raw_url,))
        if cursor.fetchone() is not None:
            return True

    if canon_url and canon_url != raw_url:
        cursor.execute("SELECT 1 FROM jobs WHERE url = ? LIMIT 1", (canon_url,))
        if cursor.fetchone() is not None:
            return True

    # Check legacy rows stored with tracking query params on the same host+path
    if canon_url:
        parsed = urlparse(canon_url)
        if parsed.netloc and parsed.path and parsed.path != "/":
            host_path = f"{parsed.netloc}{parsed.path}"
            cursor.execute("SELECT url FROM jobs WHERE LOWER(url) LIKE ?", (f"%{host_path.lower()}%",))
            for (existing_url,) in cursor.fetchall():
                if canonicalize_job_url(existing_url) == canon_url:
                    return True

    norm_tc = _normalize_title_company(title, company)
    if norm_tc is not None:
        t_norm, c_norm = norm_tc
        cursor.execute(
            "SELECT 1 FROM jobs WHERE LOWER(TRIM(title)) = ? AND LOWER(TRIM(company)) = ? LIMIT 1",
            (t_norm, c_norm),
        )
        if cursor.fetchone() is not None:
            return True

    return False

def create_connection():
    """Create a database connection to the SQLite database specified by DB_PATH."""
    conn = None
    try:
        conn = sqlite3.connect(DB_PATH, timeout=10)
        return conn
    except sqlite3.Error as e:
        print(f"Error connecting to database: {e}")
    return conn

def init_db():
    """Initialize the database schema."""
    conn = create_connection()
    if conn is not None:
        try:
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    company TEXT NOT NULL,
                    url TEXT UNIQUE NOT NULL,
                    site_source TEXT,
                    status TEXT DEFAULT 'new',
                    date_added TEXT,
                    score INTEGER,
                    missing_skills TEXT,
                    matched_skills TEXT
                )
            """)
            
            # Migration logic for existing DBs
            cursor.execute("PRAGMA table_info(jobs)")
            columns = [col[1] for col in cursor.fetchall()]
            
            if 'score' not in columns:
                cursor.execute("ALTER TABLE jobs ADD COLUMN score INTEGER")
            if 'missing_skills' not in columns:
                cursor.execute("ALTER TABLE jobs ADD COLUMN missing_skills TEXT")
            if 'matched_skills' not in columns:
                cursor.execute("ALTER TABLE jobs ADD COLUMN matched_skills TEXT")
            if 'score_profile_id' not in columns:
                cursor.execute("ALTER TABLE jobs ADD COLUMN score_profile_id INTEGER")
            if 'location' not in columns:
                cursor.execute("ALTER TABLE jobs ADD COLUMN location TEXT")
            if 'country' not in columns:
                cursor.execute("ALTER TABLE jobs ADD COLUMN country TEXT")
            if 'description' not in columns:
                cursor.execute("ALTER TABLE jobs ADD COLUMN description TEXT")
                
            # Create profiles table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS profiles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE NOT NULL,
                    description TEXT,
                    config TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)

            # Create app_settings table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)

            # Create sites table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sites (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE NOT NULL,
                    search_url TEXT,
                    job_card_selector TEXT,
                    title_selector TEXT,
                    company_selector TEXT,
                    job_url_selector TEXT,
                    location_selector TEXT
                )
            """)

            cursor.execute("PRAGMA table_info(sites)")
            site_cols = [col[1] for col in cursor.fetchall()]
            if 'location_selector' not in site_cols:
                cursor.execute("ALTER TABLE sites ADD COLUMN location_selector TEXT")
            if 'search_input_selector' not in site_cols:
                cursor.execute("ALTER TABLE sites ADD COLUMN search_input_selector TEXT")
            if 'expand_button_selector' not in site_cols:
                cursor.execute("ALTER TABLE sites ADD COLUMN expand_button_selector TEXT")
            if 'is_career_directory' not in site_cols:
                cursor.execute("ALTER TABLE sites ADD COLUMN is_career_directory INTEGER DEFAULT 0")
            
            # Create search_configs table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS search_configs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    site_id INTEGER NOT NULL,
                    search_terms TEXT,
                    locations TEXT,
                    filters TEXT,
                    FOREIGN KEY(site_id) REFERENCES sites(id) ON DELETE CASCADE
                )
            """)
            
            # Create companies table for direct crawling/ATS harvesting
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS companies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    careers_url TEXT UNIQUE NOT NULL,
                    job_card_selector TEXT,
                    title_selector TEXT,
                    company_selector TEXT,
                    job_url_selector TEXT,
                    date_added TEXT,
                    website TEXT,
                    ats_type TEXT,
                    ats_url TEXT,
                    tech_stack TEXT,
                    industry_category TEXT,
                    countries TEXT
                )
            """)
            
            # Migration logic for existing DBs (companies table)
            cursor.execute("PRAGMA table_info(companies)")
            comp_columns = [col[1] for col in cursor.fetchall()]
            for new_col in ['website', 'ats_type', 'ats_url', 'tech_stack', 'industry_category', 'countries', 'location_selector']:
                if new_col not in comp_columns:
                    cursor.execute(f"ALTER TABLE companies ADD COLUMN {new_col} TEXT")

            # Create profile_deliveries table for idempotent per-profile email delta tracking
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS profile_deliveries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profile_id INTEGER NOT NULL,
                    job_id INTEGER NOT NULL,
                    run_id TEXT NOT NULL,
                    delivered_at TEXT NOT NULL,
                    UNIQUE(profile_id, job_id)
                )
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_profile_deliveries_lookup
                ON profile_deliveries(profile_id, job_id)
            """)

            # Persistent single-domain crawl queue & per-run history
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS crawl_domains (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    domain_key TEXT UNIQUE NOT NULL,
                    display_name TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    source_kind TEXT NOT NULL,
                    priority_tier INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    cursor_json TEXT,
                    last_started_at TEXT,
                    last_completed_at TEXT,
                    next_eligible_at TEXT,
                    last_duration_sec REAL DEFAULT 0,
                    last_discovered_count INTEGER DEFAULT 0,
                    last_passed_count INTEGER DEFAULT 0,
                    last_block_count INTEGER DEFAULT 0,
                    last_error TEXT,
                    consecutive_failures INTEGER DEFAULT 0,
                    total_completions INTEGER DEFAULT 0
                )
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_crawl_domains_schedule
                ON crawl_domains(status, priority_tier, next_eligible_at, last_completed_at)
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS crawl_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    domain_key TEXT NOT NULL,
                    source_kind TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    finished_at TEXT NOT NULL,
                    duration_sec REAL DEFAULT 0,
                    outcome TEXT NOT NULL,
                    discovered_count INTEGER DEFAULT 0,
                    passed_count INTEGER DEFAULT 0,
                    block_count INTEGER DEFAULT 0,
                    error_summary TEXT
                )
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_crawl_runs_finished
                ON crawl_runs(finished_at, domain_key)
            """)

            # Enable WAL mode for better concurrency
            cursor.execute("PRAGMA journal_mode=WAL")
                
            conn.commit()
        except sqlite3.Error as e:
            print(f"Error initializing database: {e}")
        finally:
            conn.close()

def job_exists(url, title=None, company=None):
    """Return True if a job already exists in `jobs` (any status) by canonical URL or (title, company)."""
    conn = create_connection()
    if conn is not None:
        try:
            cursor = conn.cursor()
            return _job_exists_on_cursor(cursor, url, title=title, company=company)
        except sqlite3.Error as e:
            print(f"Error checking existing job: {e}")
            return False
        finally:
            conn.close()
    return False


def is_duplicate(url, title=None, company=None):
    """Check if the given job already exists in the database (canonical URL or title+company, any status)."""
    return job_exists(url, title=title, company=company)


def add_job(title, company, url, site_source, score=None, missing_skills=None, matched_skills=None, score_profile_id=None, location=None, country=None, description=None):
    """Add a new job to the database if it doesn't already exist (canonical URL or title+company). Returns inserted job id or None."""
    conn = create_connection()
    if conn is not None:
        try:
            cursor = conn.cursor()
            clean_url = canonicalize_job_url(url) or (url or "").strip()
            if _job_exists_on_cursor(cursor, clean_url, title=title, company=company):
                return None

            date_added = datetime.datetime.now().isoformat()
            
            import json
            if isinstance(missing_skills, list):
                missing_skills = json.dumps(missing_skills)
            if isinstance(matched_skills, list):
                matched_skills = json.dumps(matched_skills)
                
            cursor.execute("""
                INSERT OR IGNORE INTO jobs (title, company, url, site_source, status, date_added, score, missing_skills, matched_skills, score_profile_id, location, country, description)
                VALUES (?, ?, ?, ?, 'new', ?, ?, ?, ?, ?, ?, ?, ?)
            """, (title, company, clean_url, site_source, date_added, score, missing_skills, matched_skills, score_profile_id, location, country, description))
            conn.commit()
            return cursor.lastrowid if cursor.rowcount > 0 else None
        except sqlite3.Error as e:
            print(f"Error adding job: {e}")
        finally:
            conn.close()
    return None

# Initialize DB on import
init_db()


def update_job_status(job_id, status):
    """Update a job's status."""
    val_status = status.lower()
    if val_status not in ['new', 'applied to', 'rejected']:
        print(f"Invalid status: {status}")
        return False
        
    conn = create_connection()
    if conn is not None:
        try:
            cursor = conn.cursor()
            cursor.execute("UPDATE jobs SET status = ? WHERE id = ?", (val_status, job_id))
            conn.commit()
            return cursor.rowcount > 0
        except sqlite3.Error as e:
            print(f"Error updating job status: {e}")
            return False
        finally:
            conn.close()
    return False

def update_job_description(job_id, description):
    """Store or update the full job description text for a job."""
    conn = create_connection()
    if conn is not None:
        try:
            cursor = conn.cursor()
            cursor.execute("UPDATE jobs SET description = ? WHERE id = ?", (description or "", job_id))
            conn.commit()
            return cursor.rowcount > 0
        except sqlite3.Error as e:
            print(f"Error updating job description: {e}")
            return False
        finally:
            conn.close()
    return False

def get_new_jobs():
    """Fetch all 'new' jobs from the database as a list of dictionaries."""
    conn = create_connection()
    jobs = []
    if conn is not None:
        try:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM jobs WHERE status = 'new' ORDER BY id DESC")
            rows = cursor.fetchall()
            for row in rows:
                jobs.append(dict(row))
        except sqlite3.Error as e:
            print(f"Error fetching new jobs: {e}")
        finally:
            conn.close()
    return jobs

# --- Site Configuration CRUD Methods ---

def add_site(
    name,
    search_url,
    job_card_selector,
    title_selector,
    company_selector,
    job_url_selector,
    location_selector=None,
    search_input_selector=None,
    expand_button_selector=None,
    is_career_directory=0,
):
    conn = create_connection()
    site_id = None
    if conn is not None:
        try:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO sites (
                    name, search_url, job_card_selector, title_selector, company_selector,
                    job_url_selector, location_selector, search_input_selector,
                    expand_button_selector, is_career_directory
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                name,
                search_url,
                job_card_selector,
                title_selector,
                company_selector,
                job_url_selector,
                location_selector,
                search_input_selector,
                expand_button_selector,
                int(bool(is_career_directory)),
            ))
            conn.commit()
            site_id = cursor.lastrowid
        except sqlite3.Error as e:
            print(f"Error adding site: {e}")
        finally:
            conn.close()
    return site_id

def update_site(site_id, name, search_url, job_card_selector, title_selector, company_selector, job_url_selector, location_selector=None):
    conn = create_connection()
    success = False
    if conn is not None:
        try:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE sites 
                SET name=?, search_url=?, job_card_selector=?, title_selector=?, company_selector=?, job_url_selector=?, location_selector=?
                WHERE id=?
            """, (name, search_url, job_card_selector, title_selector, company_selector, job_url_selector, location_selector, site_id))
            conn.commit()
            success = cursor.rowcount > 0
        except sqlite3.Error as e:
            print(f"Error updating site: {e}")
        finally:
            conn.close()
    return success

def delete_site(site_id):
    conn = create_connection()
    success = False
    if conn is not None:
        try:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM sites WHERE id=?", (site_id,))
            conn.commit()
            success = cursor.rowcount > 0
        except sqlite3.Error as e:
            print(f"Error deleting site: {e}")
        finally:
            conn.close()
    return success

def get_all_sites():
    conn = create_connection()
    sites = []
    if conn is not None:
        try:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM sites")
            rows = cursor.fetchall()
            for row in rows:
                sites.append(dict(row))
        except sqlite3.Error as e:
            print(f"Error fetching sites: {e}")
        finally:
            conn.close()
    return sites

def add_search_config(site_id, search_terms, locations, filters):
    import json
    conn = create_connection()
    config_id = None
    if conn is not None:
        try:
            cursor = conn.cursor()
            st_json = json.dumps(search_terms) if isinstance(search_terms, list) else search_terms
            loc_json = json.dumps(locations) if isinstance(locations, list) else locations
            fil_json = json.dumps(filters) if isinstance(filters, dict) else filters
            
            cursor.execute("""
                INSERT INTO search_configs (site_id, search_terms, locations, filters)
                VALUES (?, ?, ?, ?)
            """, (site_id, st_json, loc_json, fil_json))
            conn.commit()
            config_id = cursor.lastrowid
        except sqlite3.Error as e:
            print(f"Error adding search config: {e}")
        finally:
            conn.close()
    return config_id

def update_search_config(config_id, site_id, search_terms, locations, filters):
    import json
    conn = create_connection()
    success = False
    if conn is not None:
        try:
            cursor = conn.cursor()
            st_json = json.dumps(search_terms) if isinstance(search_terms, list) else search_terms
            loc_json = json.dumps(locations) if isinstance(locations, list) else locations
            fil_json = json.dumps(filters) if isinstance(filters, dict) else filters
            
            cursor.execute("""
                UPDATE search_configs 
                SET site_id=?, search_terms=?, locations=?, filters=?
                WHERE id=?
            """, (site_id, st_json, loc_json, fil_json, config_id))
            conn.commit()
            success = cursor.rowcount > 0
        except sqlite3.Error as e:
            print(f"Error updating search config: {e}")
        finally:
            conn.close()
    return success

def delete_search_config(config_id):
    conn = create_connection()
    success = False
    if conn is not None:
        try:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM search_configs WHERE id=?", (config_id,))
            conn.commit()
            success = cursor.rowcount > 0
        except sqlite3.Error as e:
            print(f"Error deleting config: {e}")
        finally:
            conn.close()
    return success

def get_all_search_configs():
    import json
    conn = create_connection()
    configs = []
    if conn is not None:
        try:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            # Join with sites to make it easy to use in auto_scour.py
            cursor.execute("""
                SELECT c.*, s.name as site_name, s.search_url, s.job_card_selector, 
                       s.title_selector, s.company_selector, s.job_url_selector, s.location_selector,
                       s.search_input_selector, s.expand_button_selector, s.is_career_directory
                FROM search_configs c
                JOIN sites s ON c.site_id = s.id
            """)
            rows = cursor.fetchall()
            for row in rows:
                d = dict(row)
                d['search_terms'] = json.loads(d['search_terms']) if d['search_terms'] else []
                d['locations'] = json.loads(d['locations']) if d['locations'] else []
                d['filters'] = json.loads(d['filters']) if d['filters'] else {}
                configs.append(d)
        except sqlite3.Error as e:
            print(f"Error fetching search configs: {e}")
        finally:
            conn.close()
    return configs

# --- Companies CRUD Methods ---

def add_company(name, careers_url, job_card_selector, title_selector, company_selector, job_url_selector, website=None, ats_type=None, ats_url=None, tech_stack=None, industry_category=None, countries=None):
    import datetime
    import json
    conn = create_connection()
    company_id = None
    if conn is not None:
        try:
            cursor = conn.cursor()
            date_added = datetime.datetime.now().isoformat()
            
            ts_str = json.dumps(tech_stack) if isinstance(tech_stack, list) else tech_stack
            cnt_str = json.dumps(countries) if isinstance(countries, list) else countries
            
            cursor.execute("""
                INSERT OR IGNORE INTO companies (name, careers_url, job_card_selector, title_selector, company_selector, job_url_selector, date_added, website, ats_type, ats_url, tech_stack, industry_category, countries)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (name, careers_url, job_card_selector, title_selector, company_selector, job_url_selector, date_added, website, ats_type, ats_url, ts_str, industry_category, cnt_str))
            conn.commit()
            company_id = cursor.lastrowid
        except sqlite3.Error as e:
            print(f"Error adding company: {e}")
        finally:
            conn.close()
    return company_id

def update_company(company_id, name, careers_url, job_card_selector, title_selector, company_selector, job_url_selector, website=None, ats_type=None, ats_url=None, tech_stack=None, industry_category=None, countries=None):
    import json
    conn = create_connection()
    success = False
    if conn is not None:
        try:
            cursor = conn.cursor()
            ts_str = json.dumps(tech_stack) if isinstance(tech_stack, list) else tech_stack
            cnt_str = json.dumps(countries) if isinstance(countries, list) else countries
            
            cursor.execute("""
                UPDATE companies 
                SET name=?, careers_url=?, job_card_selector=?, title_selector=?, company_selector=?, job_url_selector=?, website=?, ats_type=?, ats_url=?, tech_stack=?, industry_category=?, countries=?
                WHERE id=?
            """, (name, careers_url, job_card_selector, title_selector, company_selector, job_url_selector, website, ats_type, ats_url, ts_str, industry_category, cnt_str, company_id))
            conn.commit()
            success = cursor.rowcount > 0
        except sqlite3.Error as e:
            print(f"Error updating company: {e}")
        finally:
            conn.close()
    return success

def delete_company(company_id):
    conn = create_connection()
    success = False
    if conn is not None:
        try:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM companies WHERE id=?", (company_id,))
            conn.commit()
            success = cursor.rowcount > 0
        except sqlite3.Error as e:
            print(f"Error deleting company: {e}")
        finally:
            conn.close()
    return success

def get_all_companies():
    conn = create_connection()
    companies = []
    if conn is not None:
        try:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM companies")
            rows = cursor.fetchall()
            for row in rows:
                companies.append(dict(row))
        except sqlite3.Error as e:
            print(f"Error fetching companies: {e}")
        finally:
            conn.close()
    return companies

def company_exists_by_domain(domain):
    conn = create_connection()
    if conn is not None:
        try:
            cursor = conn.cursor()
            # simple LIKE comparison to check if domain is in careers_url
            cursor.execute("SELECT id FROM companies WHERE careers_url LIKE ?", ('%' + domain + '%',))
            row = cursor.fetchone()
            return row is not None
        except sqlite3.Error as e:
            print(f"Error checking company domain: {e}")
            return False
        finally:
            conn.close()
    return False

def reject_jobs_below_score(threshold):
    """Reject jobs that have a match score <= threshold."""
    conn = create_connection()
    updated_count = 0
    if conn is not None:
        try:
            cursor = conn.cursor()
            cursor.execute("UPDATE jobs SET status = 'rejected' WHERE status = 'new' AND score <= ?", (threshold,))
            conn.commit()
            updated_count = cursor.rowcount
        except sqlite3.Error as e:
            print(f"Error rejecting jobs by score: {e}")
        finally:
            conn.close()
    return updated_count

def clean_blacklisted_companies_from_db(blacklist_file="blacklist.json"):
    """Delete companies from the database if their domain or name matches the blacklist."""
    from urllib.parse import urlparse
    import json
    
    if not os.path.exists(blacklist_file):
        print(f"[!] Blacklist file not found: {blacklist_file}")
        return 0
        
    with open(blacklist_file, "r", encoding="utf-8") as f:
        blacklist = json.load(f)
    if not isinstance(blacklist, list):
        return 0
    blacklist_set = {b.lower().strip() for b in blacklist if b}

    conn = create_connection()
    if conn is None:
        return 0
        
    deleted_count = 0
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id, name, careers_url, ats_url FROM companies")
        rows = cursor.fetchall()
        
        ids_to_delete = []
        for cid, name, c_url, a_url in rows:
            url = c_url or a_url or ""
            is_bl = False
            if url:
                host = urlparse(url).netloc.lower().strip()
                if host and (host in blacklist_set or (host.startswith("www.") and host[4:] in blacklist_set)):
                    is_bl = True
                else:
                    parts = host.split(".")
                    for i in range(1, len(parts) - 1):
                        if ".".join(parts[i:]) in blacklist_set:
                            is_bl = True
                            break
            if not is_bl and name and name.lower().strip() in blacklist_set:
                is_bl = True
                
            if is_bl:
                ids_to_delete.append(cid)
                
        if ids_to_delete:
            cursor.executemany("DELETE FROM companies WHERE id = ?", [(i,) for i in ids_to_delete])
            conn.commit()
            deleted_count = len(ids_to_delete)
    except sqlite3.Error as e:
        print(f"Error cleaning blacklisted companies from DB: {e}")
    finally:
        conn.close()
        
    return deleted_count


# --- Profile Delivery Tracking Methods ---

def get_undelivered_jobs_for_profile(profile_id, min_score=0, limit=50, include_unscoped=True):
    """
    Fetch 'new' jobs that have not yet been delivered to `profile_id` and meet `min_score`.
    Also deduplicates against already-delivered jobs (and within the batch) by canonical URL
    and normalized (title, company) so rotated tracking query params never cause re-emails.
    """
    conn = create_connection()
    jobs = []
    if conn is not None:
        try:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            # Build canonical keys of everything already delivered to this profile
            cursor.execute("""
                SELECT j.url, j.title, j.company
                FROM profile_deliveries pd
                JOIN jobs j ON j.id = pd.job_id
                WHERE pd.profile_id = ?
            """, (int(profile_id),))
            seen_urls = set()
            seen_tc = set()
            for row in cursor.fetchall():
                cu = canonicalize_job_url(row["url"])
                if cu:
                    seen_urls.add(cu)
                tc = _normalize_title_company(row["title"], row["company"])
                if tc:
                    seen_tc.add(tc)

            if include_unscoped:
                profile_clause = "(j.score_profile_id = ? OR j.score_profile_id IS NULL)"
            else:
                profile_clause = "j.score_profile_id = ?"
            cursor.execute(f"""
                SELECT j.*
                FROM jobs j
                WHERE j.status = 'new'
                  AND COALESCE(j.score, 0) >= ?
                  AND {profile_clause}
                  AND NOT EXISTS (
                      SELECT 1
                      FROM profile_deliveries pd
                      WHERE pd.profile_id = ? AND pd.job_id = j.id
                  )
                ORDER BY COALESCE(j.score, 0) DESC, j.id DESC
            """, (int(min_score), int(profile_id), int(profile_id)))

            for row in cursor.fetchall():
                item = dict(row)
                cu = canonicalize_job_url(item.get("url"))
                tc = _normalize_title_company(item.get("title"), item.get("company"))
                if (cu and cu in seen_urls) or (tc and tc in seen_tc):
                    continue
                if cu:
                    seen_urls.add(cu)
                if tc:
                    seen_tc.add(tc)
                jobs.append(item)
                if len(jobs) >= int(limit):
                    break
        except sqlite3.Error as e:
            print(f"Error fetching undelivered jobs for profile {profile_id}: {e}")
        finally:
            conn.close()
    return jobs


def record_profile_deliveries(profile_id, job_ids, run_id):
    """Idempotently record delivered job IDs for a profile. Returns count of newly inserted rows."""
    if not job_ids:
        return 0
    conn = create_connection()
    inserted = 0
    if conn is not None:
        try:
            cursor = conn.cursor()
            now = datetime.datetime.now(datetime.timezone.utc).isoformat()
            for jid in job_ids:
                cursor.execute("""
                    INSERT OR IGNORE INTO profile_deliveries (profile_id, job_id, run_id, delivered_at)
                    VALUES (?, ?, ?, ?)
                """, (int(profile_id), int(jid), str(run_id), now))
                inserted += cursor.rowcount
            conn.commit()
        except sqlite3.Error as e:
            print(f"Error recording profile deliveries: {e}")
        finally:
            conn.close()
    return inserted


def get_profile_delivery_stats(profile_id):
    """Return total delivered count and latest delivery timestamp for a profile."""
    conn = create_connection()
    stats = {"delivered_count": 0, "last_delivered_at": None}
    if conn is not None:
        try:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT COUNT(*), MAX(delivered_at)
                FROM profile_deliveries
                WHERE profile_id = ?
            """, (int(profile_id),))
            row = cursor.fetchone()
            if row:
                stats["delivered_count"] = row[0] or 0
                stats["last_delivered_at"] = row[1]
        except sqlite3.Error as e:
            print(f"Error fetching delivery stats: {e}")
        finally:
            conn.close()
    return stats


def deduplicate_search_configs():
    """
    Idempotently remove duplicate rows in `search_configs` sharing the same `site_id`,
    keeping the lowest id row for each site. Returns count of deleted duplicate rows.
    """
    conn = create_connection()
    deleted = 0
    if conn is not None:
        try:
            cursor = conn.cursor()
            cursor.execute("""
                DELETE FROM search_configs
                WHERE id NOT IN (
                    SELECT MIN(id) FROM search_configs GROUP BY site_id
                )
            """)
            deleted = cursor.rowcount
            conn.commit()
        except sqlite3.Error as e:
            print(f"Error deduplicating search_configs: {e}")
        finally:
            conn.close()
    return deleted


def upsert_companies_bulk(companies):
    """
    Fast, idempotent bulk insert/enrich of companies from JSON fixtures.
    Inserts new companies by unique `careers_url` and backfills missing metadata
    (ats_type, ats_url, selectors, website, tech_stack, industry_category, countries)
    on existing rows without clobbering populated values.
    Returns dict with inserted/updated counts.
    """
    import json

    stats = {"inserted": 0, "updated": 0, "skipped": 0}
    if not companies:
        return stats

    conn = create_connection()
    if conn is None:
        return stats

    try:
        cursor = conn.cursor()
        now = datetime.datetime.now().isoformat()

        cursor.execute("SELECT id, careers_url, ats_type, ats_url, job_card_selector FROM companies")
        existing = {
            row[1]: {"id": row[0], "ats_type": row[2], "ats_url": row[3], "job_card_selector": row[4]}
            for row in cursor.fetchall()
            if row[1]
        }

        to_insert = []
        to_update = []

        for c in companies:
            if not isinstance(c, dict):
                stats["skipped"] += 1
                continue
            cname = (c.get("name") or "").strip()
            curl = (c.get("careers_url") or "").strip()
            if not cname or not curl:
                stats["skipped"] += 1
                continue

            ts = c.get("tech_stack")
            ts_str = json.dumps(ts) if isinstance(ts, list) else ts
            cnt = c.get("countries")
            cnt_str = json.dumps(cnt) if isinstance(cnt, list) else cnt

            ats_type = (c.get("ats_type") or "").strip() or None
            ats_url = (c.get("ats_url") or "").strip() or None
            card_sel = c.get("job_card_selector") or ""
            title_sel = c.get("title_selector") or ""
            comp_sel = c.get("company_selector") or ""
            url_sel = c.get("job_url_selector") or ""
            loc_sel = c.get("location_selector") or None
            website = c.get("website") or None
            industry = c.get("industry_category") or c.get("category") or None

            if curl not in existing:
                to_insert.append((
                    cname, curl, card_sel, title_sel, comp_sel, url_sel,
                    now, website, ats_type, ats_url, ts_str, industry, cnt_str, loc_sel
                ))
                existing[curl] = {"id": None, "ats_type": ats_type, "ats_url": ats_url, "job_card_selector": card_sel}
            else:
                cur_row = existing[curl]
                needs_ats = (not cur_row.get("ats_type") and ats_type) or (not cur_row.get("ats_url") and ats_url)
                needs_sel = not cur_row.get("job_card_selector") and card_sel
                if cur_row.get("id") is not None and (needs_ats or needs_sel):
                    to_update.append((
                        ats_type or cur_row.get("ats_type"),
                        ats_url or cur_row.get("ats_url"),
                        card_sel or cur_row.get("job_card_selector") or "",
                        title_sel,
                        comp_sel,
                        url_sel,
                        loc_sel,
                        website,
                        ts_str,
                        industry,
                        cnt_str,
                        cur_row["id"],
                    ))

        if to_insert:
            cursor.executemany("""
                INSERT OR IGNORE INTO companies (
                    name, careers_url, job_card_selector, title_selector, company_selector,
                    job_url_selector, date_added, website, ats_type, ats_url, tech_stack,
                    industry_category, countries, location_selector
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, to_insert)
            stats["inserted"] = cursor.rowcount

        if to_update:
            cursor.executemany("""
                UPDATE companies
                SET ats_type = COALESCE(NULLIF(ats_type, ''), ?),
                    ats_url = COALESCE(NULLIF(ats_url, ''), ?),
                    job_card_selector = COALESCE(NULLIF(job_card_selector, ''), ?),
                    title_selector = COALESCE(NULLIF(title_selector, ''), ?),
                    company_selector = COALESCE(NULLIF(company_selector, ''), ?),
                    job_url_selector = COALESCE(NULLIF(job_url_selector, ''), ?),
                    location_selector = COALESCE(NULLIF(location_selector, ''), ?),
                    website = COALESCE(NULLIF(website, ''), ?),
                    tech_stack = COALESCE(NULLIF(tech_stack, ''), ?),
                    industry_category = COALESCE(NULLIF(industry_category, ''), ?),
                    countries = COALESCE(NULLIF(countries, ''), ?)
                WHERE id = ?
            """, to_update)
            stats["updated"] = cursor.rowcount

        conn.commit()
    except sqlite3.Error as e:
        print(f"Error in upsert_companies_bulk: {e}")
    finally:
        conn.close()
    return stats


# --- Persistent Single-Domain Crawl Queue Methods ---

DEFAULT_TIER_REFRESH_HOURS = {
    0: 12,  # ats_host (fast API harvesting)
    1: 24,  # job_board (thorough pages 1-5)
    2: 48,  # direct_company (long-tail ~8.5k company pages)
}


def _utc_now_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _utc_offset_iso(hours):
    return (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=float(hours))).isoformat()


def _normalize_queue_domain(url_or_host):
    raw = (url_or_host or "").strip()
    if not raw:
        return ""
    if "://" in raw or raw.startswith("//"):
        host = urlparse(raw).netloc.lower().strip()
    else:
        host = raw.lower().split("/")[0].strip()
    if ":" in host:
        host = host.split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    for root in ("linkedin.com", "indeed.com", "glassdoor.com", "ziprecruiter.com"):
        if host.endswith("." + root) or host == root:
            return root
    return host


def sync_crawl_domains(blacklist_set=None):
    """
    Idempotently populate `crawl_domains` from `search_configs JOIN sites` and `companies`.
    Preserves existing progress/cursor/timestamps for already-known domains and inserts
    any newly discovered domains across all 3 tiers:
      - Tier 0: ats_host (`ats:<ats_type>`)
      - Tier 1: job_board (`board:<normalized_domain>`)
      - Tier 2: direct_company (`direct:<normalized_domain>`)
    Returns dict with counts of inserted and total domains.
    """
    bl = {b.lower().strip() for b in (blacklist_set or set()) if b}

    def _is_bl(dom, name=""):
        if not bl:
            return False
        if dom:
            if dom in bl or f"www.{dom}" in bl:
                return True
            parts = dom.split(".")
            for i in range(1, len(parts) - 1):
                if ".".join(parts[i:]) in bl:
                    return True
        if name and name.lower().strip() in bl:
            return True
        return False

    conn = create_connection()
    if conn is None:
        return {"inserted": 0, "total": 0}

    try:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        desired = {}  # domain_key -> (display_name, domain, source_kind, priority_tier)

        # Tier 1: Job Boards from search_configs JOIN sites
        cursor.execute("""
            SELECT DISTINCT s.name, s.search_url
            FROM search_configs c
            JOIN sites s ON c.site_id = s.id
            WHERE s.search_url IS NOT NULL AND TRIM(s.search_url) != ''
        """)
        for row in cursor.fetchall():
            sname = (row["name"] or "").strip()
            dom = _normalize_queue_domain(row["search_url"])
            if not dom or _is_bl(dom, sname):
                continue
            dkey = f"board:{dom}"
            if dkey not in desired:
                desired[dkey] = (sname or dom, dom, "job_board", 1)

        # Tier 0 (ATS) & Tier 2 (Direct Companies) from companies
        known_ats = {
            "greenhouse", "lever", "ashby", "workable", "smartrecruiters", "workday",
            "teamtailor", "recruitee", "bamboohr", "breezy", "jobvite", "join", "personio",
        }
        cursor.execute("SELECT name, careers_url, ats_type, ats_url FROM companies")
        for row in cursor.fetchall():
            cname = (row["name"] or "").strip()
            ats_type = (row["ats_type"] or "").strip().lower()
            url = (row["ats_url"] or row["careers_url"] or "").strip()
            dom = _normalize_queue_domain(url)
            if not dom or _is_bl(dom, cname):
                continue
            if ats_type in known_ats:
                dkey = f"ats:{ats_type}"
                if dkey not in desired:
                    desired[dkey] = (f"ATS ({ats_type})", ats_type, "ats_host", 0)
            else:
                dkey = f"direct:{dom}"
                if dkey not in desired:
                    desired[dkey] = (cname or dom, dom, "direct_company", 2)

        cursor.execute("SELECT domain_key FROM crawl_domains")
        existing_keys = {r[0] for r in cursor.fetchall()}

        to_insert = [
            (dkey, vals[0], vals[1], vals[2], vals[3])
            for dkey, vals in desired.items()
            if dkey not in existing_keys
        ]
        if to_insert:
            cursor.executemany("""
                INSERT OR IGNORE INTO crawl_domains (
                    domain_key, display_name, domain, source_kind, priority_tier, status
                )
                VALUES (?, ?, ?, ?, ?, 'pending')
            """, to_insert)
        conn.commit()

        cursor.execute("SELECT COUNT(*) FROM crawl_domains")
        total = cursor.fetchone()[0]
        return {"inserted": len(to_insert), "total": total}
    except sqlite3.Error as e:
        print(f"Error syncing crawl_domains: {e}")
        return {"inserted": 0, "total": 0}
    finally:
        conn.close()


def claim_next_domain(allowed_kinds=None, target_domain=None, now_utc=None):
    """
    Claim the next domain to crawl strictly one domain at a time.
    Rules:
      1. If `target_domain` is explicitly specified (domain_key or domain substring), claim it.
      2. Otherwise, if any eligible domain has `status = 'in_progress'` (checkpointed mid-domain),
         ALWAYS resume it first so domains complete 100% before advancing.
      3. Otherwise, select the highest-priority due domain (`next_eligible_at IS NULL OR next_eligible_at <= now_utc`),
         ordered by `priority_tier ASC`, oldest `last_completed_at` first, then `domain_key ASC`.
    Marks claimed domain `status = 'in_progress'` and updates `last_started_at`.
    Returns domain dict (with parsed `cursor`) or None if nothing is due.
    """
    import json

    now_iso = now_utc or _utc_now_iso()
    conn = create_connection()
    if conn is None:
        return None

    try:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        kind_clause = ""
        kind_params = []
        if allowed_kinds:
            placeholders = ",".join("?" for _ in allowed_kinds)
            kind_clause = f" AND source_kind IN ({placeholders})"
            kind_params = list(allowed_kinds)

        row = None
        if target_domain:
            td = target_domain.strip().lower()
            cursor.execute(f"""
                SELECT * FROM crawl_domains
                WHERE (LOWER(domain_key) = ? OR LOWER(domain) = ? OR LOWER(display_name) = ?)
                {kind_clause}
                ORDER BY priority_tier ASC, domain_key ASC
                LIMIT 1
            """, [td, _normalize_queue_domain(td), td] + kind_params)
            row = cursor.fetchone()
        else:
            # 1. Always resume an in-progress checkpointed domain first
            cursor.execute(f"""
                SELECT * FROM crawl_domains
                WHERE status = 'in_progress'
                {kind_clause}
                ORDER BY priority_tier ASC, last_started_at ASC, domain_key ASC
                LIMIT 1
            """, kind_params)
            row = cursor.fetchone()

            # 2. Otherwise pick the highest-priority due domain in the current sweep cycle
            if row is None:
                cursor.execute(f"""
                    SELECT * FROM crawl_domains
                    WHERE status != 'in_progress'
                      AND (next_eligible_at IS NULL OR next_eligible_at <= ?)
                    {kind_clause}
                    ORDER BY COALESCE(total_completions, 0) ASC,
                             priority_tier ASC,
                             COALESCE(last_completed_at, '') ASC,
                             domain_key ASC
                    LIMIT 1
                """, [now_iso] + kind_params)
                row = cursor.fetchone()

        if row is None:
            return None

        d = dict(row)
        cursor.execute("""
            UPDATE crawl_domains
            SET status = 'in_progress', last_started_at = ?
            WHERE id = ?
        """, (now_iso, d["id"]))
        conn.commit()

        d["status"] = "in_progress"
        d["last_started_at"] = now_iso
        try:
            d["cursor"] = json.loads(d["cursor_json"]) if d.get("cursor_json") else {}
        except Exception:
            d["cursor"] = {}
        return d
    except sqlite3.Error as e:
        print(f"Error claiming next domain: {e}")
        return None
    finally:
        conn.close()


def update_domain_cursor_progress(domain_key, cursor_dict):
    """
    Atomically persist mid-domain `cursor_json` for an `in_progress` domain without
    inserting a `crawl_runs` row, so progress survives runner timeouts or crashes.
    """
    import json

    conn = create_connection()
    if conn is None:
        return False

    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE crawl_domains
            SET cursor_json = ?
            WHERE domain_key = ?
            """,
            (json.dumps(cursor_dict or {}), domain_key),
        )
        conn.commit()
        return cursor.rowcount > 0
    except sqlite3.Error as e:
        print(f"Error updating cursor progress for {domain_key}: {e}")
        return False
    finally:
        conn.close()


def checkpoint_domain_cursor(domain_key, cursor_dict, duration_sec=0.0, discovered_count=0, passed_count=0, block_count=0, run_id="local"):
    """
    Persist mid-domain checkpoint state when a mega-domain hits a soft slice time budget,
    leaving `status = 'in_progress'` so the next run resumes this exact domain until 100% done.
    """
    import json

    now_iso = _utc_now_iso()
    conn = create_connection()
    if conn is None:
        return False

    try:
        cursor = conn.cursor()
        cursor.execute("SELECT source_kind, last_started_at FROM crawl_domains WHERE domain_key = ?", (domain_key,))
        row = cursor.fetchone()
        source_kind = row[0] if row else "unknown"
        started_at = row[1] if (row and row[1]) else now_iso

        cursor.execute("""
            UPDATE crawl_domains
            SET status = 'in_progress',
                cursor_json = ?,
                last_duration_sec = COALESCE(last_duration_sec, 0) + ?,
                last_discovered_count = COALESCE(last_discovered_count, 0) + ?,
                last_passed_count = COALESCE(last_passed_count, 0) + ?,
                last_block_count = COALESCE(last_block_count, 0) + ?
            WHERE domain_key = ?
        """, (
            json.dumps(cursor_dict or {}),
            float(duration_sec),
            int(discovered_count),
            int(passed_count),
            int(block_count),
            domain_key,
        ))
        cursor.execute("""
            INSERT INTO crawl_runs (
                run_id, domain_key, source_kind, started_at, finished_at, duration_sec,
                outcome, discovered_count, passed_count, block_count, error_summary
            )
            VALUES (?, ?, ?, ?, ?, ?, 'checkpointed', ?, ?, ?, NULL)
        """, (
            str(run_id), domain_key, source_kind, started_at, now_iso, float(duration_sec),
            int(discovered_count), int(passed_count), int(block_count),
        ))
        conn.commit()
        return True
    except sqlite3.Error as e:
        print(f"Error checkpointing domain {domain_key}: {e}")
        return False
    finally:
        conn.close()


def complete_domain(domain_key, duration_sec=0.0, discovered_count=0, passed_count=0, block_count=0, run_id="local", refresh_hours=None):
    """
    Mark a domain 100% completed, clear its cursor, reset consecutive_failures,
    and schedule `next_eligible_at` based on its priority tier refresh interval.
    """
    now_iso = _utc_now_iso()
    conn = create_connection()
    if conn is None:
        return False

    try:
        cursor = conn.cursor()
        cursor.execute("SELECT source_kind, priority_tier, last_started_at FROM crawl_domains WHERE domain_key = ?", (domain_key,))
        row = cursor.fetchone()
        source_kind = row[0] if row else "unknown"
        tier = row[1] if row else 1
        started_at = row[2] if (row and row[2]) else now_iso

        hours = refresh_hours if refresh_hours is not None else DEFAULT_TIER_REFRESH_HOURS.get(tier, 24)
        next_iso = _utc_offset_iso(hours)

        cursor.execute("""
            UPDATE crawl_domains
            SET status = 'completed',
                cursor_json = NULL,
                last_completed_at = ?,
                next_eligible_at = ?,
                last_duration_sec = ?,
                last_discovered_count = ?,
                last_passed_count = ?,
                last_block_count = ?,
                last_error = NULL,
                consecutive_failures = 0,
                total_completions = COALESCE(total_completions, 0) + 1
            WHERE domain_key = ?
        """, (
            now_iso, next_iso, float(duration_sec),
            int(discovered_count), int(passed_count), int(block_count),
            domain_key,
        ))
        cursor.execute("""
            INSERT INTO crawl_runs (
                run_id, domain_key, source_kind, started_at, finished_at, duration_sec,
                outcome, discovered_count, passed_count, block_count, error_summary
            )
            VALUES (?, ?, ?, ?, ?, ?, 'completed', ?, ?, ?, NULL)
        """, (
            str(run_id), domain_key, source_kind, started_at, now_iso, float(duration_sec),
            int(discovered_count), int(passed_count), int(block_count),
        ))
        conn.commit()
        return True
    except sqlite3.Error as e:
        print(f"Error completing domain {domain_key}: {e}")
        return False
    finally:
        conn.close()


def defer_domain_with_backoff(domain_key, reason, duration_sec=0.0, block_count=1, run_id="local", base_hours=6.0, max_hours=168.0, preserve_cursor=True):
    """
    Place a failing/blocked domain into exponential cooldown (`base_hours * 2^(failures-1)`,
    capped at `max_hours`) and record the failure reason for immediate problem-domain visibility.
    Preserves `cursor_json` by default so mid-domain progress is not lost across cooldowns.
    """
    now_iso = _utc_now_iso()
    conn = create_connection()
    if conn is None:
        return None

    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT source_kind, consecutive_failures, last_started_at FROM crawl_domains WHERE domain_key = ?",
            (domain_key,),
        )
        row = cursor.fetchone()
        source_kind = row[0] if row else "unknown"
        failures = (row[1] or 0) + 1 if row else 1
        started_at = row[2] if (row and row[2]) else now_iso

        backoff_hours = min(float(base_hours) * (2 ** (failures - 1)), float(max_hours))
        next_iso = _utc_offset_iso(backoff_hours)

        if preserve_cursor:
            cursor.execute("""
                UPDATE crawl_domains
                SET status = 'cooldown',
                    next_eligible_at = ?,
                    last_duration_sec = ?,
                    last_block_count = ?,
                    last_error = ?,
                    consecutive_failures = ?
                WHERE domain_key = ?
            """, (next_iso, float(duration_sec), int(block_count), str(reason)[:500], failures, domain_key))
        else:
            cursor.execute("""
                UPDATE crawl_domains
                SET status = 'cooldown',
                    cursor_json = NULL,
                    next_eligible_at = ?,
                    last_duration_sec = ?,
                    last_block_count = ?,
                    last_error = ?,
                    consecutive_failures = ?
                WHERE domain_key = ?
            """, (next_iso, float(duration_sec), int(block_count), str(reason)[:500], failures, domain_key))
        cursor.execute("""
            INSERT INTO crawl_runs (
                run_id, domain_key, source_kind, started_at, finished_at, duration_sec,
                outcome, discovered_count, passed_count, block_count, error_summary
            )
            VALUES (?, ?, ?, ?, ?, ?, 'blocked', 0, 0, ?, ?)
        """, (
            str(run_id), domain_key, source_kind, started_at, now_iso, float(duration_sec),
            int(block_count), str(reason)[:500],
        ))
        conn.commit()
        return {"domain_key": domain_key, "consecutive_failures": failures, "backoff_hours": backoff_hours, "next_eligible_at": next_iso}
    except sqlite3.Error as e:
        print(f"Error deferring domain {domain_key}: {e}")
        return None
    finally:
        conn.close()


def get_24h_coverage_summary(hours=24):
    """
    Summarize single-domain crawl activity over the past `hours` hours plus overall
    queue progress and top problem domains (for the daily email digest & telemetry).
    """
    cutoff_iso = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=float(hours))).isoformat()
    summary = {
        "window_hours": hours,
        "runs_count": 0,
        "domains_completed_window": 0,
        "domains_checkpointed_window": 0,
        "domains_blocked_window": 0,
        "discovered_window": 0,
        "passed_window": 0,
        "blocks_window": 0,
        "by_kind_completed_window": {},
        "queue_totals": {},
        "problem_domains": [],
    }
    conn = create_connection()
    if conn is None:
        return summary

    try:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT outcome, source_kind, COUNT(*) AS cnt,
                   COUNT(DISTINCT domain_key) AS uniq_domains,
                   COALESCE(SUM(discovered_count), 0) AS disc,
                   COALESCE(SUM(passed_count), 0) AS passed,
                   COALESCE(SUM(block_count), 0) AS blocks
            FROM crawl_runs
            WHERE finished_at >= ?
            GROUP BY outcome, source_kind
        """, (cutoff_iso,))
        completed_by_kind = {}
        for r in cursor.fetchall():
            summary["runs_count"] += r["cnt"]
            summary["discovered_window"] += r["disc"]
            summary["passed_window"] += r["passed"]
            summary["blocks_window"] += r["blocks"]
            if r["outcome"] == "completed":
                summary["domains_completed_window"] += r["uniq_domains"]
                completed_by_kind[r["source_kind"]] = completed_by_kind.get(r["source_kind"], 0) + r["uniq_domains"]
            elif r["outcome"] == "checkpointed":
                summary["domains_checkpointed_window"] += r["uniq_domains"]
            elif r["outcome"] in ("blocked", "error"):
                summary["domains_blocked_window"] += r["uniq_domains"]
        summary["by_kind_completed_window"] = completed_by_kind

        cursor.execute("""
            SELECT source_kind, status, COUNT(*) AS cnt
            FROM crawl_domains
            GROUP BY source_kind, status
        """)
        q_totals = {}
        for r in cursor.fetchall():
            sk = r["source_kind"]
            q_totals.setdefault(sk, {"total": 0, "completed": 0, "pending": 0, "in_progress": 0, "cooldown": 0})
            q_totals[sk]["total"] += r["cnt"]
            q_totals[sk][r["status"]] = q_totals[sk].get(r["status"], 0) + r["cnt"]
        summary["queue_totals"] = q_totals

        cursor.execute("""
            SELECT domain_key, display_name, source_kind, consecutive_failures, last_block_count, last_error, next_eligible_at
            FROM crawl_domains
            WHERE consecutive_failures > 0 OR status = 'cooldown'
            ORDER BY consecutive_failures DESC, last_block_count DESC, domain_key ASC
            LIMIT 10
        """)
        summary["problem_domains"] = [dict(r) for r in cursor.fetchall()]
        return summary
    except sqlite3.Error as e:
        print(f"Error building 24h coverage summary: {e}")
        return summary
    finally:
        conn.close()


def get_crawl_queue_status():
    """
    Return per-source_kind counts (`pending`, `in_progress`, `completed`, `cooldown`, `total`)
    and currently `in_progress` domains with parsed cursors.
    """
    import json

    status = {"by_kind": {}, "in_progress": []}
    conn = create_connection()
    if conn is None:
        return status

    try:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT source_kind, status, COUNT(*) AS cnt
            FROM crawl_domains
            GROUP BY source_kind, status
        """)
        for r in cursor.fetchall():
            sk = r["source_kind"]
            bucket = status["by_kind"].setdefault(
                sk, {"total": 0, "pending": 0, "in_progress": 0, "completed": 0, "cooldown": 0}
            )
            bucket["total"] += r["cnt"]
            bucket[r["status"]] = bucket.get(r["status"], 0) + r["cnt"]

        cursor.execute("""
            SELECT domain_key, display_name, source_kind, cursor_json, last_started_at
            FROM crawl_domains
            WHERE status = 'in_progress'
            ORDER BY priority_tier ASC, last_started_at ASC, domain_key ASC
        """)
        for r in cursor.fetchall():
            try:
                parsed_cursor = json.loads(r["cursor_json"]) if r["cursor_json"] else {}
            except Exception:
                parsed_cursor = {}
            status["in_progress"].append({
                "domain_key": r["domain_key"],
                "display_name": r["display_name"],
                "source_kind": r["source_kind"],
                "cursor": parsed_cursor,
                "last_started_at": r["last_started_at"],
            })
        return status
    except sqlite3.Error as e:
        print(f"Error fetching crawl queue status: {e}")
        return status
    finally:
        conn.close()


def merge_jobs_from_db(source_db_path, target_db_path=None):
    """
    Idempotently copy newly discovered rows from `source_db_path`'s `jobs` table into
    `target_db_path` (default `DB_PATH`), deduplicating via `_job_exists_on_cursor`
    without modifying `crawl_domains`, `crawl_runs`, or `profile_deliveries`.
    """
    stats = {"checked": 0, "merged": 0, "skipped": 0}
    if not source_db_path or not os.path.exists(source_db_path):
        return stats

    tgt_path = target_db_path or DB_PATH
    src_conn = None
    tgt_conn = None
    try:
        src_conn = sqlite3.connect(source_db_path, timeout=10)
        src_conn.row_factory = sqlite3.Row
        src_cur = src_conn.cursor()

        tgt_conn = sqlite3.connect(tgt_path, timeout=10)
        tgt_cur = tgt_conn.cursor()

        src_cur.execute("""
            SELECT title, company, url, site_source, status, date_added, score,
                   missing_skills, matched_skills, score_profile_id, location, country, description
            FROM jobs
            ORDER BY id ASC
        """)
        rows = src_cur.fetchall()
        for row in rows:
            stats["checked"] += 1
            raw_url = (row["url"] or "").strip()
            clean_url = canonicalize_job_url(raw_url) or raw_url
            if not clean_url or _job_exists_on_cursor(tgt_cur, clean_url, title=row["title"], company=row["company"]):
                stats["skipped"] += 1
                continue

            tgt_cur.execute("""
                INSERT OR IGNORE INTO jobs (
                    title, company, url, site_source, status, date_added, score,
                    missing_skills, matched_skills, score_profile_id, location, country, description
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                row["title"],
                row["company"],
                clean_url,
                row["site_source"],
                row["status"] or "new",
                row["date_added"] or datetime.datetime.now().isoformat(),
                row["score"],
                row["missing_skills"],
                row["matched_skills"],
                row["score_profile_id"],
                row["location"],
                row["country"],
                row["description"],
            ))
            if tgt_cur.rowcount > 0:
                stats["merged"] += 1
            else:
                stats["skipped"] += 1

        tgt_conn.commit()
        return stats
    except sqlite3.Error as e:
        print(f"Error merging jobs from {source_db_path}: {e}")
        return stats
    finally:
        if src_conn is not None:
            src_conn.close()
        if tgt_conn is not None:
            tgt_conn.close()




