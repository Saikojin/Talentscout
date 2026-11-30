import os
import sys
import json

# Ensure imports work regardless of run location
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.database import (
    add_search_config,
    add_site,
    deduplicate_search_configs,
    get_all_search_configs,
    get_all_sites,
)


def load_json(filepath):
    if os.path.exists(filepath):
        with open(filepath, "r", encoding="utf-8") as f:
            return json.load(f)
    print(f"Warning: {filepath} not found.")
    return {}


def migrate(config_file="site_selectors.json", sites_file="job_search_sites.json"):
    configs = load_json(config_file)
    sites_data = load_json(sites_file)

    sites_to_search = sites_data.get("job_search_sites", [])

    print("Migrating site profiles...")
    existing_sites = {s["name"].lower(): s["id"] for s in get_all_sites()}
    site_id_map = dict(existing_sites)

    for site_name, config in configs.items():
        if site_name.lower() in site_id_map:
            continue
        search_url = config.get("search_url", "")
        job_card_selector = config.get("job_card_selector", "")
        title_selector = config.get("title_selector", "")
        company_selector = config.get("company_selector", "")
        job_url_selector = config.get("job_url_selector", "")
        location_selector = config.get("location_selector")
        search_input_selector = config.get("search_input_selector")
        expand_button_selector = config.get("expand_button_selector")
        is_career_directory = int(bool(config.get("is_career_directory", False)))

        try:
            site_id = add_site(
                site_name,
                search_url,
                job_card_selector,
                title_selector,
                company_selector,
                job_url_selector,
                location_selector=location_selector,
                search_input_selector=search_input_selector,
                expand_button_selector=expand_button_selector,
                is_career_directory=is_career_directory,
            )
            if site_id:
                site_id_map[site_name.lower()] = site_id
        except Exception as e:
            print(f"Exception adding site {site_name}: {e}")

    # Refresh site_id_map from DB
    for db_site in get_all_sites():
        site_id_map[db_site["name"].lower()] = db_site["id"]

    # Track existing search_configs by site_id so migration is idempotent
    existing_config_site_ids = {c["site_id"] for c in get_all_search_configs()}

    print("Migrating search configurations...")
    added_count = 0
    for site in sites_to_search:
        target_name = site["name"]
        target_lower = target_name.lower()

        # Prefer exact name match first, then substring fallback
        matched_id = site_id_map.get(target_lower)
        if matched_id is None:
            for key, site_id in site_id_map.items():
                if key in target_lower or target_lower in key:
                    matched_id = site_id
                    break

        if matched_id:
            if matched_id in existing_config_site_ids:
                continue
            search_terms = site.get("search_terms", [])
            locations = site.get("locations", [])
            filters = site.get("filters", {})

            c_id = add_search_config(matched_id, search_terms, locations, filters)
            if c_id:
                existing_config_site_ids.add(matched_id)
                added_count += 1
        else:
            print(f"Warning: Could not match search config for '{target_name}' to any defined site selector.")

    removed_dups = deduplicate_search_configs()
    print(f"Migration complete! Added {added_count} search configs (removed {removed_dups} duplicates).")


if __name__ == "__main__":
    migrate()
