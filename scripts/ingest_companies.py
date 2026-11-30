import argparse
import json
import os
import sys

# Ensure imports work regardless of run location
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.append(BASE_DIR)

from scripts.database import create_connection, upsert_companies_bulk

DEFAULT_COMPANIES_JSON = os.path.join(BASE_DIR, "base_companies.json")


def ingest_companies(json_path: str = DEFAULT_COMPANIES_JSON) -> dict:
    """
    Idempotently seed and enrich the SQLite `companies` table from `base_companies.json`,
    preserving ATS metadata (`ats_type`, `ats_url`), selectors, and country/industry fields.
    """
    if not os.path.exists(json_path):
        print(f"[!] Company fixture not found: {json_path}")
        return {"inserted": 0, "updated": 0, "skipped": 0}

    with open(json_path, "r", encoding="utf-8") as f:
        companies = json.load(f)

    stats = upsert_companies_bulk(companies)
    print(
        f"[*] Company sync from {os.path.basename(json_path)} complete: "
        f"inserted={stats['inserted']}, updated={stats['updated']}, skipped={stats['skipped']}."
    )
    return stats


def export_companies_to_json(json_path: str = DEFAULT_COMPANIES_JSON) -> int:
    """
    Export all companies from SQLite `companies` table into compact, PII-free `base_companies.json`
    so CI/GitHub Actions cold caches seed the full company universe (ATS + direct careers).
    """
    conn = create_connection()
    if conn is None:
        return 0
    try:
        conn.row_factory = __import__("sqlite3").Row
        cursor = conn.cursor()
        cursor.execute("""
            SELECT name, careers_url, job_card_selector, title_selector, company_selector,
                   job_url_selector, location_selector, website, ats_type, ats_url,
                   tech_stack, industry_category, countries
            FROM companies
            WHERE careers_url IS NOT NULL AND TRIM(careers_url) != ''
            ORDER BY LOWER(TRIM(name)), careers_url
        """)
        exported = []
        for row in cursor.fetchall():
            d = dict(row)
            d["name"] = (d.get("name") or "").strip()
            d["careers_url"] = (d.get("careers_url") or "").strip()
            if not d["name"] or not d["careers_url"]:
                continue
            item = {k: v for k, v in d.items() if v not in (None, "", "[]")}
            exported.append(item)

        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(exported, f, ensure_ascii=False, separators=(",", ":"))
        print(f"[*] Exported {len(exported)} companies to {json_path}.")
        return len(exported)
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sync TalentScout companies between SQLite and base_companies.json.")
    parser.add_argument("--export-from-db", action="store_true", help="Export all SQLite companies into base_companies.json.")
    parser.add_argument("--path", type=str, default=DEFAULT_COMPANIES_JSON, help="Path to companies JSON fixture.")
    cli_args = parser.parse_args()

    if cli_args.export_from_db:
        export_companies_to_json(cli_args.path)
    else:
        ingest_companies(cli_args.path)
