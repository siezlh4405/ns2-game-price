from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from history import load_history, save_history, update_history
from price_fetcher import fetch_tw_prices
from sources.hk_store import fetch_hk_store
from sources.hk_store_detail import (
    fetch_hk_details_batch,
    load_details_cache,
)
from sources.titledb_hk import fetch_titledb_hk
from sources.tw_official import fetch_tw_official

ROOT_DIR = Path(__file__).resolve().parent.parent
MANUAL_PATH = Path(__file__).resolve().parent / "sources" / "manual.json"
CATALOG_PATH = ROOT_DIR / "data" / "catalog.json"
DETAILS_CACHE_PATH = ROOT_DIR / "data" / "details_cache.json"
HISTORY_PATH = ROOT_DIR / "data" / "history.json"
OUTPUT_PATH = ROOT_DIR / "frontend" / "public" / "data" / "games.json"
DETAILS_OUTPUT_DIR = ROOT_DIR / "frontend" / "public" / "data" / "details"

HEAVY_DETAIL_FIELDS = ("intro", "description", "screenshots")

PLATFORM_PRIORITY = {
    "switch2": 3,
    "switch2_edition": 2,
    "switch": 1,
}


def load_cached_catalog() -> list[dict[str, Any]]:
    if not CATALOG_PATH.exists():
        return []
    try:
        payload = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        items = payload.get("games", payload) if isinstance(payload, dict) else payload
        if isinstance(items, list):
            return items
    except Exception as exc:
        print(f"[catalog] Warning: failed to read {CATALOG_PATH}: {exc}")
    return []


def save_cached_catalog(catalog: dict[str, dict[str, Any]], updated_at: str) -> None:
    CATALOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    games_sorted = []
    for g in sorted(catalog.values(), key=lambda x: x["nsuid"]):
        compact = {k: v for k, v in g.items() if k not in HEAVY_DETAIL_FIELDS}
        games_sorted.append(compact)
    payload = {
        "updatedAt": updated_at,
        "count": len(games_sorted),
        "games": games_sorted,
    }
    CATALOG_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )


def load_manual_games() -> list[dict[str, Any]]:
    if not MANUAL_PATH.exists():
        return []
    try:
        items = json.loads(MANUAL_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"[manual] Failed to load manual.json: {exc}")
        return []

    games: list[dict[str, Any]] = []
    for item in items:
        nsuid = str(item.get("nsuid") or "").strip()
        if not nsuid.isdigit():
            continue
        games.append(
            {
                "nsuid": nsuid,
                "title": (item.get("title") or nsuid).strip(),
                "platform": item.get("platform") or "switch",
                "publisher": item.get("publisher") or "",
                "releaseDate": item.get("releaseDate") or "",
                "imageUrl": item.get("imageUrl") or "",
                "storeUrl": item.get("storeUrl")
                or f"https://store.nintendo.com.hk/{nsuid}",
                "sources": ["manual"],
            }
        )
    return games


def merge_catalog(lists: list[list[dict[str, Any]]]) -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for game_list in lists:
        for game in game_list:
            nsuid = game["nsuid"]
            if nsuid not in merged:
                merged[nsuid] = {
                    **game,
                    "sources": list(game.get("sources", [])),
                }
                continue

            existing = merged[nsuid]
            # Prefer higher-specificity platform (switch2 > switch2_edition > switch)
            if PLATFORM_PRIORITY.get(game.get("platform", "switch"), 0) > PLATFORM_PRIORITY.get(
                existing.get("platform", "switch"), 0
            ):
                existing["platform"] = game["platform"]

            # Fill missing metadata
            for field in (
                "title",
                "publisher",
                "releaseDate",
                "imageUrl",
                "storeUrl",
                "playersMax",
                "playersText",
                "categories",
                "languages",
                "sizeMB",
                "intro",
                "description",
                "screenshots",
            ):
                if not existing.get(field) and game.get(field):
                    existing[field] = game[field]

            # Prefer tw_official title / image when available
            if "tw_official" in game.get("sources", []):
                if game.get("title"):
                    existing["title"] = game["title"]
                if game.get("imageUrl"):
                    existing["imageUrl"] = game["imageUrl"]
                if game.get("publisher"):
                    existing["publisher"] = game["publisher"]

            for src in game.get("sources", []):
                if src not in existing["sources"]:
                    existing["sources"].append(src)

    return merged


def apply_details_cache(
    catalog: dict[str, dict[str, Any]],
    details_cache: dict[str, dict[str, Any]],
) -> None:
    """Merge cached HK store product page details into catalog entries."""
    for nsuid, detail in details_cache.items():
        if not isinstance(detail, dict) or detail.get("notFound"):
            continue
        game = catalog.get(nsuid)
        if not game:
            continue

        # Fill missing core metadata
        for field in ("publisher", "playersMax", "categories", "languages", "sizeMB"):
            if not game.get(field) and detail.get(field):
                game[field] = detail[field]

        # Prefer richer HK store detail fields when present
        for field in ("playersText", "languagesRaw", "playModes", "controllers"):
            if detail.get(field):
                game[field] = detail[field]

        # Fill heavy detail fields if missing from TitleDB
        if not game.get("description") and detail.get("description"):
            game["description"] = detail["description"]
        if not game.get("screenshots") and detail.get("screenshots"):
            game["screenshots"] = detail["screenshots"]


def write_detail_shards(
    output_games: list[dict[str, Any]],
    catalog: dict[str, dict[str, Any]],
    history: dict[str, dict[str, Any]],
) -> int:
    """Write per-shard JSON files (keyed by last 2 digits of NSUID) for on-demand modal loading."""
    DETAILS_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    shards: dict[str, dict[str, Any]] = {f"{i:02d}": {} for i in range(100)}

    total_entries = 0
    for item in output_games:
        nsuid = item["nsuid"]
        game = catalog.get(nsuid, {})
        hist_entry = history.get(nsuid) or {}
        price_history = hist_entry.get("history") or []

        detail_entry: dict[str, Any] = {}
        if game.get("intro"):
            detail_entry["intro"] = game["intro"]
        if game.get("description"):
            detail_entry["description"] = game["description"]
        if game.get("screenshots"):
            detail_entry["screenshots"] = game["screenshots"]
        if game.get("playModes"):
            detail_entry["playModes"] = game["playModes"]
        if game.get("controllers"):
            detail_entry["controllers"] = game["controllers"]
        if game.get("languagesRaw"):
            detail_entry["languagesRaw"] = game["languagesRaw"]
        if price_history:
            detail_entry["priceHistory"] = price_history

        shard_key = nsuid[-2:] if len(nsuid) >= 2 and nsuid[-2:].isdigit() else "00"
        shards[shard_key][nsuid] = detail_entry
        total_entries += 1

    for shard_key, shard_data in shards.items():
        shard_path = DETAILS_OUTPUT_DIR / f"{shard_key}.json"
        shard_path.write_text(
            json.dumps(shard_data, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )

    return total_entries


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fetch Taiwan Switch & Switch 2 eShop prices and discounts."
    )
    parser.add_argument(
        "--max-hk-pages",
        type=int,
        default=0,
        help="Limit HK store pages for quick local testing (0 = fetch all pages).",
    )
    parser.add_argument(
        "--skip-hk",
        action="store_true",
        help="Skip scraping HK store and rely on cached catalog.json + other sources.",
    )
    parser.add_argument(
        "--skip-titledb",
        action="store_true",
        help="Skip fetching blawar/titledb HK.zh.json.",
    )
    parser.add_argument(
        "--recheck-missing",
        action="store_true",
        help="Re-query NSUIDs recently marked not_found on Taiwan eShop.",
    )
    parser.add_argument(
        "--fetch-details",
        action="store_true",
        help="Fetch HK store detail pages for TW games missing players/description (local/proxy).",
    )
    parser.add_argument(
        "--fetch-all-details",
        action="store_true",
        help="Fetch HK store detail pages for all uncached TW games (local/proxy).",
    )
    parser.add_argument(
        "--details-limit",
        type=int,
        default=0,
        help="Limit number of HK store detail pages fetched in this run (0 = no limit).",
    )
    parser.add_argument(
        "--refresh-details",
        action="store_true",
        help="Re-fetch HK store detail pages even if already cached.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Concurrent workers for HK store scraping.",
    )
    args = parser.parse_args()

    now_utc = datetime.now(timezone.utc)
    updated_at = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    today_str = now_utc.strftime("%Y-%m-%d")

    cached_games = load_cached_catalog()
    print(f"[main] 0. Loaded {len(cached_games)} cached titles from data/catalog.json")

    print("[main] 1. Fetching Nintendo Taiwan official software list...")
    tw_games: list[dict[str, Any]] = []
    try:
        tw_games = fetch_tw_official()
        print(f"[main]    -> {len(tw_games)} titles from tw_official")
    except Exception as exc:
        print(f"[main]    -> tw_official failed (using cache): {exc}")

    hk_games: list[dict[str, Any]] = []
    if args.skip_hk:
        print("[main] 2. Skipping HK store (--skip-hk)")
    else:
        print("[main] 2. Fetching Nintendo HK digital store list...")
        try:
            hk_games = fetch_hk_store(
                max_pages=args.max_hk_pages, workers=args.workers
            )
            print(f"[main]    -> {len(hk_games)} titles from hk_store")
        except Exception as exc:
            print(f"[main]    -> hk_store failed (using cache): {exc}")

    titledb_games: list[dict[str, Any]] = []
    if args.skip_titledb:
        print("[main] 2b. Skipping TitleDB HK (--skip-titledb)")
    else:
        print("[main] 2b. Fetching TitleDB HK/TW catalog (HK.zh.json)...")
        try:
            titledb_games = fetch_titledb_hk()
            print(f"[main]    -> {len(titledb_games)} titles from titledb_hk")
        except Exception as exc:
            print(f"[main]    -> titledb_hk failed (using cache): {exc}")

    manual_games = load_manual_games()
    print(f"[main]    -> {len(manual_games)} titles from manual.json")

    catalog = merge_catalog([cached_games, tw_games, hk_games, titledb_games, manual_games])
    details_cache = load_details_cache(DETAILS_CACHE_PATH)
    apply_details_cache(catalog, details_cache)
    print(
        f"[main] 3. Merged unique NSUIDs: {len(catalog)} "
        f"(details cache: {len(details_cache)})"
    )

    # Skip recently confirmed not_found NSUIDs (7-day TTL) to keep daily runs fast & rate-limit safe
    nsuids_to_query: list[str] = []
    skipped_missing = 0
    for nsuid, game in catalog.items():
        if not args.recheck_missing:
            not_found_at = game.get("twNotFoundAt")
            if not_found_at:
                try:
                    checked_dt = datetime.strptime(not_found_at, "%Y-%m-%d").replace(
                        tzinfo=timezone.utc
                    )
                    if (now_utc - checked_dt).days < 7:
                        skipped_missing += 1
                        continue
                except ValueError:
                    pass
        nsuids_to_query.append(nsuid)

    print(
        f"[main] 4. Querying Taiwan eShop prices (country=TW) for {len(nsuids_to_query)} NSUIDs "
        f"(skipped {skipped_missing} recently not_found)..."
    )
    prices = fetch_tw_prices(nsuids_to_query, country="TW", lang="zh")

    # Record TW availability back into catalog.json before saving
    tw_available_nsuids: list[str] = []
    for nsuid, price_info in prices.items():
        game = catalog.get(nsuid)
        if not game:
            continue
        if price_info["salesStatus"] == "not_found" or price_info["regularPrice"] is None:
            game["twNotFoundAt"] = today_str
        else:
            game.pop("twNotFoundAt", None)
            tw_available_nsuids.append(nsuid)

    if args.fetch_details or args.fetch_all_details:
        if args.fetch_all_details:
            detail_targets = tw_available_nsuids
        else:
            detail_targets = [
                n
                for n in tw_available_nsuids
                if not catalog[n].get("playersMax") or not catalog[n].get("description")
            ]
        if args.details_limit > 0:
            detail_targets = detail_targets[: args.details_limit]
        if detail_targets:
            fetch_hk_details_batch(
                detail_targets,
                details_cache,
                DETAILS_CACHE_PATH,
                workers=args.workers,
                refresh=args.refresh_details,
            )
            apply_details_cache(catalog, details_cache)

    if catalog:
        save_cached_catalog(catalog, updated_at)

    history = load_history(HISTORY_PATH)

    output_games: list[dict[str, Any]] = []
    on_sale_count = 0
    switch2_count = 0
    all_time_low_count = 0

    for nsuid, game in catalog.items():
        price_info = prices.get(nsuid)
        if not price_info:
            continue
        if price_info["salesStatus"] == "not_found":
            continue
        if price_info["regularPrice"] is None:
            continue

        regular_price = price_info["regularPrice"]
        discount_price = price_info["discountPrice"]
        current_price = discount_price if discount_price is not None else regular_price
        is_on_sale = discount_price is not None and discount_price < regular_price

        all_time_low, is_all_time_low, _ = update_history(
            history, nsuid, current_price, regular_price, today_str
        )

        if is_on_sale:
            on_sale_count += 1
        if game["platform"] in ("switch2", "switch2_edition"):
            switch2_count += 1
        if is_all_time_low:
            all_time_low_count += 1

        output_games.append(
            {
                "nsuid": nsuid,
                "title": game["title"],
                "platform": game["platform"],
                "publisher": game["publisher"],
                "releaseDate": game["releaseDate"],
                "imageUrl": game["imageUrl"],
                "storeUrl": game["storeUrl"],
                "playersMax": game.get("playersMax"),
                "playersText": game.get("playersText") or "",
                "categories": game.get("categories") or [],
                "languages": game.get("languages") or [],
                "sizeMB": game.get("sizeMB"),
                "salesStatus": price_info["salesStatus"],
                "currency": price_info["currency"],
                "regularPrice": regular_price,
                "discountPrice": discount_price,
                "currentPrice": current_price,
                "discountPercent": price_info["discountPercent"],
                "discountStart": price_info["discountStart"],
                "discountEnd": price_info["discountEnd"],
                "isOnSale": is_on_sale,
                "allTimeLow": all_time_low,
                "isAllTimeLow": is_all_time_low,
                "sources": game["sources"],
            }
        )

    # Sort: on-sale first (highest discount%), then lowest currentPrice
    output_games.sort(
        key=lambda g: (
            0 if g["isOnSale"] else 1,
            -g["discountPercent"],
            g["currentPrice"],
            g["title"],
        )
    )

    save_history(HISTORY_PATH, history, updated_at)

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updatedAt": updated_at,
        "country": "TW",
        "currency": "TWD",
        "stats": {
            "total": len(output_games),
            "onSale": on_sale_count,
            "switch2": switch2_count,
            "allTimeLow": all_time_low_count,
        },
        "games": output_games,
    }
    OUTPUT_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    if not args.skip_titledb or args.fetch_details or args.fetch_all_details or details_cache:
        shard_count = write_detail_shards(output_games, catalog, history)
        print(f"[main] Wrote {shard_count} detail entries across 100 shards -> {DETAILS_OUTPUT_DIR}")

    print(
        f"[main] Done! Saved {len(output_games)} TW games "
        f"({on_sale_count} on sale, {switch2_count} Switch 2) -> {OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
