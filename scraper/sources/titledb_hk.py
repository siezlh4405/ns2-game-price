from __future__ import annotations

import json
import urllib.request
from typing import Any

TITLEDB_HK_URL = "https://raw.githubusercontent.com/blawar/titledb/master/HK.zh.json"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _format_release_date(raw: Any) -> str:
    if raw is None:
        return ""
    s = str(raw).strip()
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    return s


def _detect_platform(title: str) -> str:
    lower = title.lower()
    if "switch 2 edition" in lower:
        return "switch2_edition"
    if "switch 2" in lower or "ns2" in lower:
        return "switch2"
    return "switch"


def fetch_titledb_hk() -> list[dict[str, Any]]:
    """Fetch HK/TW region NSUID catalog from blawar/titledb (HK.zh.json).

    Taiwan and Hong Kong eShops share the same Nintendo Asia NSUID namespace.
    This source is hosted on GitHub Raw, so it works reliably from GitHub Actions CI
    without being blocked by store.nintendo.com.hk's regional IP filtering.
    """
    req = urllib.request.Request(
        TITLEDB_HK_URL,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    games: list[dict[str, Any]] = []
    for entry in payload.values():
        if not isinstance(entry, dict):
            continue

        # Skip demos and non-game DLC/add-ons (keep 7001 base games and 7007 bundles)
        if entry.get("isDemo"):
            continue

        nsuid_raw = entry.get("nsuId")
        if nsuid_raw is None:
            continue
        nsuid = str(nsuid_raw).strip()
        if not nsuid.isdigit() or not nsuid.startswith(("7001", "7007")):
            continue

        title = (entry.get("name") or "").strip()
        if not title:
            continue

        image_url = (
            entry.get("bannerUrl")
            or entry.get("iconUrl")
            or entry.get("frontBoxArt")
            or ""
        )

        players_raw = entry.get("numberOfPlayers")
        players_max: int | None = None
        if isinstance(players_raw, int) and players_raw > 0:
            players_max = players_raw
        elif isinstance(players_raw, str) and players_raw.strip().isdigit():
            val = int(players_raw.strip())
            if val > 0:
                players_max = val

        categories = [
            str(c).strip()
            for c in (entry.get("category") or [])
            if isinstance(c, str) and str(c).strip()
        ]
        languages = [
            str(lang).strip().lower()
            for lang in (entry.get("languages") or [])
            if isinstance(lang, str) and str(lang).strip()
        ]

        size_raw = entry.get("size")
        size_mb: int | None = None
        if isinstance(size_raw, (int, float)) and size_raw > 0:
            size_mb = max(1, round(size_raw / (1024 * 1024)))

        screenshots = [
            str(u).strip()
            for u in (entry.get("screenshots") or [])
            if isinstance(u, str) and str(u).strip().startswith("http")
        ][:6]

        games.append(
            {
                "nsuid": nsuid,
                "title": title,
                "platform": _detect_platform(title),
                "publisher": (entry.get("publisher") or "").strip(),
                "releaseDate": _format_release_date(entry.get("releaseDate")),
                "imageUrl": image_url,
                "storeUrl": f"https://store.nintendo.com.hk/{nsuid}",
                "playersMax": players_max,
                "categories": categories,
                "languages": languages,
                "sizeMB": size_mb,
                "intro": (entry.get("intro") or "").strip(),
                "description": (entry.get("description") or "").strip(),
                "screenshots": screenshots,
                "sources": ["titledb_hk"],
            }
        )

    return games
