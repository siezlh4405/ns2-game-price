from __future__ import annotations

import html as html_lib
import json
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

ATTR_BLOCK_RE = re.compile(
    r'<div class="product-attribute\s+([^"]+)">\s*'
    r'<div class="product-attribute-title">(.*?)</div>\s*'
    r'<div class="product-attribute-val">(.*?)</div>\s*</div>',
    re.DOTALL,
)
MFR_DESC_RE = re.compile(
    r'<div class="product-attribute[^"]*mfr_description[^"]*">.*?'
    r'<div class="product-attribute-content[^"]*"[^>]*>(.*?)</div>',
    re.DOTALL,
)
FREE_DESC_RE = re.compile(
    r'<div class="product-attribute[^"]*free_description[^"]*">.*?'
    r'<div class="product-attribute-content[^"]*"[^>]*>(.*?)</div>',
    re.DOTALL,
)
GALLERY_IMG_RE = re.compile(r'"img"\s*:\s*"(https:\\/\\/[^"]+|https://[^"]+)"')
TAG_RE = re.compile(r"<[^>]+>")
SIZE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(GB|MB|KB)", re.IGNORECASE)

LANG_NAME_TO_CODE: dict[str, str] = {
    "繁體中文": "zh",
    "簡體中文": "zh",
    "中文": "zh",
    "英文": "en",
    "英語": "en",
    "日文": "ja",
    "日語": "ja",
    "韓文": "ko",
    "韓語": "ko",
    "法文": "fr",
    "德文": "de",
    "西班牙文": "es",
    "義大利文": "it",
    "意大利文": "it",
    "荷蘭文": "nl",
    "葡萄牙文": "pt",
    "俄羅斯文": "ru",
    "俄文": "ru",
    "波蘭文": "pl",
    "泰文": "th",
}


def _clean_html_text(raw: str, preserve_newlines: bool = False) -> str:
    text = raw
    if preserve_newlines:
        text = re.sub(r"(?i)<br\s*/?>", "\n", text)
        text = re.sub(r"(?i)</p\s*>", "\n\n", text)
        text = re.sub(r"(?i)</li\s*>", "\n", text)
    text = TAG_RE.sub(" ", text)
    text = html_lib.unescape(text)
    if preserve_newlines:
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
        # Collapse 3+ blank lines into max 2
        cleaned = "\n".join(lines)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        return cleaned.strip()
    return re.sub(r"\s+", " ", text).strip()


def _parse_players(val_html: str) -> tuple[int | None, str]:
    text = _clean_html_text(val_html)
    # Typical HK store text: "✕ 1 ~ 4" or "✕ 1 ~ 1" or "1~2人"
    nums = [int(n) for n in re.findall(r"\d+", text)]
    if not nums:
        return None, ""
    max_p = max(nums)
    min_p = min(nums)
    if min_p == max_p:
        return max_p, f"{max_p} 人"
    return max_p, f"{min_p} ~ {max_p} 人"


def _parse_languages(raw_text: str) -> tuple[list[str], str]:
    parts = [p.strip() for p in re.split(r"[,，、/]", raw_text) if p.strip()]
    codes: list[str] = []
    for p in parts:
        code = LANG_NAME_TO_CODE.get(p)
        if not code:
            for k, v in LANG_NAME_TO_CODE.items():
                if k in p:
                    code = v
                    break
        if code and code not in codes:
            codes.append(code)
    normalized_raw = "、".join(parts)
    return codes, normalized_raw


def _parse_size_mb(raw_text: str) -> int | None:
    # Take the largest listed size if multiple platforms (e.g. Switch + Switch 2) are shown
    best_mb: int | None = None
    for num_str, unit in SIZE_RE.findall(raw_text):
        val = float(num_str)
        u = unit.upper()
        if u == "GB":
            mb = round(val * 1024)
        elif u == "MB":
            mb = round(val)
        else:
            mb = max(1, round(val / 1024))
        if best_mb is None or mb > best_mb:
            best_mb = mb
    return best_mb


def parse_hk_detail_html(page_html: str) -> dict[str, Any]:
    detail: dict[str, Any] = {}
    attrs: dict[str, str] = {}

    for m in ATTR_BLOCK_RE.finditer(page_html):
        cls = m.group(1).strip()
        val_html = m.group(3)
        attrs[cls] = val_html

    for cls, val_html in attrs.items():
        if "no_of_players" in cls:
            max_p, p_text = _parse_players(val_html)
            if max_p is not None:
                detail["playersMax"] = max_p
            if p_text:
                detail["playersText"] = p_text
        elif "supported_languages" in cls:
            raw_langs = _clean_html_text(val_html)
            codes, normalized_raw = _parse_languages(raw_langs)
            if codes:
                detail["languages"] = codes
            if normalized_raw:
                detail["languagesRaw"] = normalized_raw
        elif "game_category" in cls:
            raw_cats = _clean_html_text(val_html)
            cats = [c.strip() for c in re.split(r"[,，、/]", raw_cats) if c.strip()]
            if cats:
                detail["categories"] = cats
        elif "required_space" in cls:
            size_mb = _parse_size_mb(_clean_html_text(val_html))
            if size_mb is not None:
                detail["sizeMB"] = size_mb
        elif cls == "publisher" or cls.startswith("publisher "):
            pub = _clean_html_text(val_html)
            if pub:
                detail["publisher"] = pub
        elif "supported_play_modes" in cls:
            modes: list[str] = []
            if "tv_mode" in val_html:
                modes.append("tv")
            if "tabletop_mode" in val_html:
                modes.append("tabletop")
            if "handheld_mode" in val_html:
                modes.append("handheld")
            if modes:
                detail["playModes"] = modes
        elif "supported_controllers" in cls:
            ctrl = _clean_html_text(val_html)
            if ctrl:
                detail["controllers"] = ctrl

    desc_m = MFR_DESC_RE.search(page_html)
    desc_text = ""
    if desc_m:
        desc_text = _clean_html_text(desc_m.group(1), preserve_newlines=True)
    if not desc_text:
        free_m = FREE_DESC_RE.search(page_html)
        if free_m:
            desc_text = _clean_html_text(free_m.group(1), preserve_newlines=True)
    if desc_text:
        detail["description"] = desc_text

    screenshots: list[str] = []
    seen_imgs: set[str] = set()
    for m in GALLERY_IMG_RE.finditer(page_html):
        img_url = m.group(1).replace("\\/", "/")
        if img_url not in seen_imgs:
            seen_imgs.add(img_url)
            screenshots.append(img_url)
    # Usually the first gallery image is the cover; keep screenshots after it if > 1
    if len(screenshots) > 1:
        detail["screenshots"] = screenshots[1:7]
    elif screenshots:
        detail["screenshots"] = screenshots[:6]

    return detail


def fetch_single_hk_detail(nsuid: str, timeout: int = 20) -> dict[str, Any] | None:
    url = f"https://store.nintendo.com.hk/{nsuid}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            page_html = resp.read().decode("utf-8", errors="ignore")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {"notFound": True}
        raise
    return parse_hk_detail_html(page_html)


def load_details_cache(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        items = payload.get("items", payload) if isinstance(payload, dict) else {}
        if isinstance(items, dict):
            return items
    except Exception as exc:
        print(f"[hk_detail] Warning: failed to read {path}: {exc}")
    return {}


def save_details_cache(
    path: Path, cache: dict[str, dict[str, Any]], updated_at: str
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updatedAt": updated_at,
        "count": len(cache),
        "items": cache,
    }
    path.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )


def fetch_hk_details_batch(
    nsuids: list[str],
    cache: dict[str, dict[str, Any]],
    cache_path: Path,
    workers: int = 2,
    delay_sec: float = 0.5,
    refresh: bool = False,
) -> int:
    """Fetch missing HK store detail pages and merge into cache (in-place).

    Stops early if store.nintendo.com.hk begins returning HTTP 429 rate limits so
    already-fetched items are safely preserved in cache.
    """
    targets = [n for n in nsuids if refresh or n not in cache]
    if not targets:
        print("[hk_detail] All target NSUIDs are already cached.")
        return 0

    safe_workers = max(1, min(workers, 3))
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(
        f"[hk_detail] Fetching {len(targets)} product detail pages from "
        f"store.nintendo.com.hk (workers={safe_workers}, delay={delay_sec}s)..."
    )

    fetched_count = 0
    consecutive_429 = 0
    rate_limited = False

    def worker(nsuid: str) -> tuple[str, dict[str, Any] | None, bool]:
        if delay_sec > 0:
            time.sleep(delay_sec)
        for attempt in range(3):
            try:
                data = fetch_single_hk_detail(nsuid)
                return nsuid, data, False
            except urllib.error.HTTPError as exc:
                if exc.code == 429:
                    if attempt == 2:
                        return nsuid, None, True
                    time.sleep(3.0 * (attempt + 1))
                    continue
                if attempt == 2:
                    print(f"[hk_detail] Failed {nsuid}: {exc}")
                    return nsuid, None, False
                time.sleep(1.0 * (attempt + 1))
            except Exception as exc:
                if attempt == 2:
                    print(f"[hk_detail] Failed {nsuid}: {exc}")
                    return nsuid, None, False
                time.sleep(1.0 * (attempt + 1))
        return nsuid, None, False

    batch_size = 25
    completed = 0
    for start in range(0, len(targets), batch_size):
        if rate_limited:
            break
        chunk = targets[start : start + batch_size]
        with ThreadPoolExecutor(max_workers=safe_workers) as executor:
            futures = {executor.submit(worker, n): n for n in chunk}
            for future in as_completed(futures):
                completed += 1
                nsuid, data, hit_429 = future.result()
                if hit_429:
                    consecutive_429 += 1
                    if consecutive_429 >= 5:
                        rate_limited = True
                elif data is not None:
                    consecutive_429 = 0
                    data["fetchedAt"] = now_iso
                    cache[nsuid] = data
                    fetched_count += 1
        save_details_cache(cache_path, cache, now_iso)
        print(
            f"[hk_detail] Progress: {completed}/{len(targets)} "
            f"(saved {fetched_count})"
        )
        if rate_limited:
            print(
                "[hk_detail] Hit HTTP 429 rate limit; stopping early. "
                "Re-run later with --fetch-details to continue from cache."
            )
            break

    return fetched_count
