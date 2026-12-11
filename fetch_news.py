#!/usr/bin/env python3
"""
個人用モバイルニュースリーダー 自動収集・翻訳・フィルタリングスクリプト
- 24時間以内の公開RSS・登録ブログRSS・YouTube RSS記事を収集
- YouTube動画は新しい順（公開日時降順）でソートして検索・抽出
- 登録ブログはHTMLの<link rel="alternate">や定番パスからRSSを自動検出して巡回
- 週刊誌・ゴシップ・PR釣り記事・政治家動静/スキャンダルを除外
- 集約元ではなく元媒体名を出典として抽出（Yahoo!ニュースも元媒体名を解決）
- 海外メディア記事の見出し・リードを日本語翻訳
- 1タブあたり同一媒体最大6件に制限
"""

from __future__ import annotations

import json
import re
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import feedparser
import requests
from bs4 import BeautifulSoup
from dateutil import parser as date_parser

try:
    from deep_translator import GoogleTranslator
except ImportError:
    GoogleTranslator = None

BASE_DIR = Path(__file__).resolve().parent.parent
SOURCES_PATH = BASE_DIR / "scripts" / "sources.json"
CACHE_PATH = BASE_DIR / "data" / "channel_cache.json"
BLOG_CACHE_PATH = BASE_DIR / "data" / "blog_rss_cache.json"
OUTPUT_PATH = BASE_DIR / "data" / "news.json"

MAX_AGE_HOURS = 24
MAX_PER_SOURCE = 6
REQUEST_TIMEOUT = 12
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    )
}

EXCLUDED_MEDIA = [
    "週刊文春", "文春オンライン", "週刊新潮", "デイリー新潮", "FRIDAY", "フライデー",
    "FLASH", "SmartFLASH", "女性自身", "週刊女性", "週刊女性PRIME", "NEWSポストセブン",
    "日刊ゲンダイ", "東スポ", "東京スポーツ", "アサ芸", "アサ芸プラス", "まいじつ",
    "サイゾー", "日刊サイゾー", "リアルライブ", "J-CAST", "Sirabee", "しらべぇ",
    "モデルプレス", "ENCOUNT", "クランクイン", "ねとらぼ", "ピンズバ", "アダルトポータル"
]

EXCLUDED_KEYWORDS = [
    r"\[PR\]", r"【PR】", r"PR：", r"Sponsored", r"タイアップ", r"特別企画", r"広告",
    r"限定クーポン", r"今だけ", r"衝撃の", r"驚愕", r"ヤバすぎ", r"必見！",
    r"不倫", r"熱愛", r"破局", r"電撃結婚", r"離婚", r"匂わせ", r"炎上", r"暴露",
    r"激変", r"劣化", r"すっぴん", r"私服姿", r"逮捕", r"書類送検", r"謝罪",
    r"裏話", r"ブチギレ", r"涙の告白", r"重大発表", r"芸能界引退", r"干された"
]
EXCLUDED_PATTERN = re.compile("|".join(EXCLUDED_KEYWORDS), re.IGNORECASE)

POLITICS_EXCLUDE_KEYWORDS = [
    r"首相動静", r"動静", r"会食", r"宴会", r"パーティー券", r"裏金", r"不記載",
    r"疑惑", r"失言", r"舌戦", r"ヤジ", r"辞任要求", r"内閣支持率", r"政党支持率",
    r"世論調査", r"派閥", r"公認問題", r"スキャンダル", r"献金問題", r"週刊誌報道"
]
POLITICS_EXCLUDE_PATTERN = re.compile("|".join(POLITICS_EXCLUDE_KEYWORDS), re.IGNORECASE)

AGGREGATOR_NAMES = {
    "yahoo!ニュース", "yahoo! japan", "yahooニュース", "yahoo!ニュース主要",
    "yahoo!ニュース国内", "yahoo!ニュース経済", "はてなブックマーク",
    "google ニュース", "google news", "livedoor ニュース", "line news",
    "スマートニュース", "smartnews", "msn", "dメニューニュース", "au webポータル"
}

DOMAIN_MEDIA_MAP = {
    "reuters.com": "Reuters",
    "jp.reuters.com": "Reuters",
    "cnbc.com": "CNBC",
    "nikkei-cnbc.co.jp": "日経CNBC",
    "finance.yahoo.com": "Yahoo! Finance",
    "fisco.jp": "FISCO",
    "web.fisco.jp": "FISCO",
    "nhk.or.jp": "NHK",
    "news.web.nhk": "NHK",
    "nikkei.com": "日本経済新聞",
    "bloomberg.co.jp": "Bloomberg",
    "bloomberg.com": "Bloomberg",
    "bbc.com": "BBC",
    "bbc.co.uk": "BBC",
    "cnn.co.jp": "CNN.co.jp",
    "hinatazaka46.com": "日向坂46公式サイト",
    "carp.co.jp": "広島東洋カープ公式",
    "sanfrecce.co.jp": "サンフレッチェ広島公式",
    "jfa.jp": "JFA公式",
    "natalie.mu": "ナタリー",
    "chugoku-np.co.jp": "中国新聞",
    "nikkansports.com": "日刊スポーツ",
    "daily.co.jp": "デイリースポーツ",
    "soccerdigestweb.com": "サッカーダイジェスト",
    "gekisaka.jp": "ゲキサカ",
    "kabutan.jp": "株探",
    "toyokeizai.net": "東洋経済オンライン",
    "jetro.go.jp": "ジェトロ",
    "jimin.jp": "自由民主党"
}

COMMON_RSS_PATHS = [
    "feed",
    "index.rdf",
    "atom.xml",
    "rss.xml",
    "rss",
    "feeds/posts/default?alt=rss",
    "?xml"
]


def load_json(path: Path, default: Any) -> Any:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def clean_html(raw_html: str) -> str:
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")
    text = soup.get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text).strip()


def is_japanese_text(text: str) -> bool:
    if not text:
        return True
    jp_chars = len(re.findall(r"[\u3040-\u30ff\u4e00-\u9faf]", text))
    return jp_chars >= max(3, int(len(text) * 0.15))


def translate_to_ja(text: str, cache: dict[str, str]) -> str:
    if not text or is_japanese_text(text):
        return text
    if text in cache:
        return cache[text]
    if GoogleTranslator is None:
        return text
    try:
        translated = GoogleTranslator(source="auto", target="ja").translate(text[:1200])
        if translated:
            cache[text] = translated
            time.sleep(0.15)
            return translated
    except Exception:
        pass
    return text


def parse_entry_datetime(entry: Any) -> datetime | None:
    for key in ("published", "updated", "created"):
        val = entry.get(key)
        if val:
            try:
                dt = date_parser.parse(val)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
            except Exception:
                continue
    for key in ("published_parsed", "updated_parsed"):
        parsed = entry.get(key)
        if parsed:
            try:
                return datetime(*parsed[:6], tzinfo=timezone.utc)
            except Exception:
                continue
    return None


def resolve_yahoo_pickup_source(pickup_url: str) -> str | None:
    if "news.yahoo.co.jp" not in pickup_url:
        return None
    try:
        resp = requests.get(pickup_url, headers=HEADERS, timeout=10)
        if not resp.ok:
            return None
        soup = BeautifulSoup(resp.text, "html.parser")
        for sel in ('a[href*="/articles/"]', 'span[class*="media"]', 'p[class*="source"]'):
            el = soup.select_one(sel)
            if el:
                txt = el.get_text(" ", strip=True)
                if txt and len(txt) <= 28 and txt.lower() not in AGGREGATOR_NAMES:
                    m = re.match(r"^([^\d（(]+)", txt)
                    if m:
                        cand = m.group(1).strip()
                        if 2 <= len(cand) <= 24 and cand.lower() not in AGGREGATOR_NAMES:
                            return cand
        if soup.title and soup.title.string and " - " in soup.title.string:
            tail = soup.title.string.rsplit(" - ", 1)[-1].strip()
            if 2 <= len(tail) <= 24 and tail.lower() not in AGGREGATOR_NAMES:
                return tail
    except Exception:
        pass
    return None


def resolve_original_source(entry: Any, fallback_name: str, feed_type: str = "") -> str:
    src = entry.get("source")
    if isinstance(src, dict) and src.get("title"):
        cand = src["title"].strip()
        if cand.lower() not in AGGREGATOR_NAMES:
            return cand

    title = entry.get("title", "")
    for sep in (" - ", " | "):
        if sep in title:
            tail = title.rsplit(sep, 1)[-1].strip()
            if 2 <= len(tail) <= 26 and tail.lower() not in AGGREGATOR_NAMES:
                return tail

    link = entry.get("link", "")
    if feed_type == "yahoo_topics" and link:
        yahoo_src = resolve_yahoo_pickup_source(link)
        if yahoo_src:
            return yahoo_src

    if link:
        host = urlparse(link).netloc.lower().lstrip("www.")
        for domain, media_name in DOMAIN_MEDIA_MAP.items():
            if host == domain or host.endswith("." + domain):
                return media_name
        if host and "news.google.com" not in host and "yahoo.co.jp" not in host and "b.hatena.ne.jp" not in host:
            return fallback_name or host

    return fallback_name


def strip_source_suffix(title: str, source_name: str) -> str:
    for sep in (" - ", " | "):
        if f"{sep}{source_name}" in title:
            return title.rsplit(f"{sep}{source_name}", 1)[0].strip()
    if " - " in title:
        head, tail = title.rsplit(" - ", 1)
        if len(tail.strip()) <= 30:
            return head.strip()
    return title.strip()


def should_exclude(title: str, summary: str, source_name: str, tab_id: str) -> bool:
    combined = f"{title} {summary}"
    for m in EXCLUDED_MEDIA:
        if m.lower() in source_name.lower():
            return True
    if EXCLUDED_PATTERN.search(combined):
        return True
    if tab_id == "politics_econ" and POLITICS_EXCLUDE_PATTERN.search(combined):
        return True
    return False


def resolve_youtube_channel_id(url: str, cache: dict[str, str]) -> str | None:
    if "/channel/" in url:
        m = re.search(r"/channel/(UC[0-9A-Za-z_-]+)", url)
        if m:
            return m.group(1)

    clean_url = url.split("?")[0].rstrip("/")
    if clean_url in cache:
        return cache[clean_url]

    try:
        resp = requests.get(clean_url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
        if resp.ok:
            m = re.search(r'"channelId":"(UC[0-9A-Za-z_-]+)"', resp.text)
            if not m:
                m = re.search(r'channel_id=(UC[0-9A-Za-z_-]+)', resp.text)
            if m:
                cid = m.group(1)
                cache[clean_url] = cid
                return cid
    except Exception:
        pass
    return None


def discover_blog_rss_url(blog_url: str, blog_cache: dict[str, str]) -> str | None:
    if blog_url in blog_cache:
        return blog_cache[blog_url]

    # 1. HTMLの <link rel="alternate" type="application/rss+xml|atom+xml"> から探す
    try:
        resp = requests.get(blog_url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
        if resp.ok:
            soup = BeautifulSoup(resp.text, "html.parser")
            for link_el in soup.find_all("link", rel=lambda r: r and "alternate" in r):
                t = (link_el.get("type") or "").lower()
                href = link_el.get("href")
                if href and ("rss" in t or "atom" in t or "rdf" in t):
                    rss_url = urljoin(blog_url, href)
                    blog_cache[blog_url] = rss_url
                    return rss_url
    except Exception:
        pass

    # 2. 定番のRSSパスを試行
    base = blog_url.rstrip("/") + "/"
    for suffix in COMMON_RSS_PATHS:
        cand = urljoin(base, suffix)
        try:
            r = requests.get(cand, headers=HEADERS, timeout=8)
            if r.ok and ("<rss" in r.text[:500] or "<feed" in r.text[:500] or "<rdf:RDF" in r.text[:500]):
                blog_cache[blog_url] = cand
                return cand
        except Exception:
            continue

    return None


def fetch_tab_rss(tab: dict[str, Any], now_utc: datetime, trans_cache: dict[str, str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    cutoff = now_utc - timedelta(hours=MAX_AGE_HOURS)
    tab_id = tab["id"]

    for feed_cfg in tab.get("rss", []):
        try:
            resp = requests.get(feed_cfg["url"], headers=HEADERS, timeout=REQUEST_TIMEOUT)
            if not resp.ok:
                continue
            parsed = feedparser.parse(resp.content)
        except Exception:
            continue

        for entry in parsed.entries:
            dt = parse_entry_datetime(entry)
            if not dt or dt < cutoff:
                continue

            source_name = resolve_original_source(entry, feed_cfg["name"], feed_cfg.get("type", ""))
            raw_title = clean_html(entry.get("title", ""))
            title = strip_source_suffix(raw_title, source_name)
            summary = clean_html(entry.get("summary", "") or entry.get("description", ""))
            if len(summary) > 180:
                summary = summary[:177] + "..."

            if not title or should_exclude(title, summary, source_name, tab_id):
                continue

            is_foreign = feed_cfg.get("lang") == "en" or not is_japanese_text(title)
            title_ja = translate_to_ja(title, trans_cache) if is_foreign else title
            summary_ja = translate_to_ja(summary, trans_cache) if (is_foreign and summary) else summary

            items.append({
                "id": entry.get("id") or entry.get("link"),
                "tab": tab_id,
                "kind": "article",
                "title": title_ja,
                "original_title": title if is_foreign and title_ja != title else "",
                "summary": summary_ja,
                "url": entry.get("link", ""),
                "source": source_name,
                "published_at": dt.isoformat(),
                "is_translated": bool(is_foreign and title_ja != title),
                "thumbnail": ""
            })

    return items


def fetch_tab_blogs(
    tab: dict[str, Any],
    now_utc: datetime,
    blog_cache: dict[str, str],
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    cutoff = now_utc - timedelta(hours=MAX_AGE_HOURS)
    tab_id = tab["id"]

    for blog_cfg in tab.get("blogs", []):
        blog_url = blog_cfg["url"]
        blog_name = blog_cfg["name"]
        rss_url = discover_blog_rss_url(blog_url, blog_cache)
        if not rss_url:
            continue
        try:
            resp = requests.get(rss_url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
            if not resp.ok:
                continue
            parsed = feedparser.parse(resp.content)
        except Exception:
            continue

        for entry in parsed.entries:
            dt = parse_entry_datetime(entry)
            if not dt or dt < cutoff:
                continue

            title = clean_html(entry.get("title", ""))
            summary = clean_html(entry.get("summary", "") or entry.get("description", ""))
            if len(summary) > 180:
                summary = summary[:177] + "..."
            if not title or should_exclude(title, summary, blog_name, tab_id):
                continue

            items.append({
                "id": entry.get("id") or entry.get("link"),
                "tab": tab_id,
                "kind": "article",
                "title": title,
                "original_title": "",
                "summary": summary,
                "url": entry.get("link", "") or blog_url,
                "source": blog_name,
                "published_at": dt.isoformat(),
                "is_translated": False,
                "thumbnail": ""
            })

    return items


def fetch_tab_youtube(
    tab: dict[str, Any],
    now_utc: datetime,
    channel_cache: dict[str, str],
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    cutoff = now_utc - timedelta(hours=MAX_AGE_HOURS)
    tab_id = tab["id"]

    for yt_url in tab.get("youtube", []):
        cid = resolve_youtube_channel_id(yt_url, channel_cache)
        if not cid:
            continue
        rss_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
        try:
            resp = requests.get(rss_url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
            if not resp.ok:
                continue
            parsed = feedparser.parse(resp.content)
        except Exception:
            continue

        channel_name = parsed.feed.get("title", "YouTube")
        # 動画を新しい順（公開日時降順）でソートしてから抽出
        dated_entries: list[tuple[datetime, Any]] = []
        for entry in parsed.entries:
            dt = parse_entry_datetime(entry)
            if dt:
                dated_entries.append((dt, entry))
        dated_entries.sort(key=lambda pair: pair[0], reverse=True)

        for dt, entry in dated_entries:
            if dt < cutoff:
                break
            title = clean_html(entry.get("title", ""))
            summary = clean_html(entry.get("summary", ""))
            if len(summary) > 140:
                summary = summary[:137] + "..."
            if not title or should_exclude(title, summary, channel_name, tab_id):
                continue

            video_id = entry.get("yt_videoid", "")
            thumb = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg" if video_id else ""
            items.append({
                "id": entry.get("id") or entry.get("link"),
                "tab": tab_id,
                "kind": "youtube",
                "title": title,
                "original_title": "",
                "summary": summary,
                "url": entry.get("link", ""),
                "source": channel_name,
                "published_at": dt.isoformat(),
                "is_translated": False,
                "thumbnail": thumb
            })

    # チャンネル横断でも新しい順でソートして返す
    items.sort(key=lambda x: x["published_at"], reverse=True)
    return items


def limit_per_source(items: list[dict[str, Any]], max_per_source: int = MAX_PER_SOURCE) -> list[dict[str, Any]]:
    sorted_items = sorted(items, key=lambda x: x["published_at"], reverse=True)
    seen_urls: set[str] = set()
    counts: dict[str, int] = defaultdict(int)
    result: list[dict[str, Any]] = []

    for item in sorted_items:
        url = item.get("url", "")
        if url in seen_urls:
            continue
        src = item.get("source", "不明")
        if counts[src] >= max_per_source:
            continue
        seen_urls.add(url)
        counts[src] += 1
        result.append(item)

    return result


def main() -> None:
    now_utc = datetime.now(timezone.utc)
    sources_cfg = load_json(SOURCES_PATH, {"tabs": []})
    channel_cache: dict[str, str] = load_json(CACHE_PATH, {})
    blog_cache: dict[str, str] = load_json(BLOG_CACHE_PATH, {})
    trans_cache: dict[str, str] = {}

    all_tabs_data: dict[str, list[dict[str, Any]]] = {}
    for tab in sources_cfg.get("tabs", []):
        rss_items = fetch_tab_rss(tab, now_utc, trans_cache)
        blog_items = fetch_tab_blogs(tab, now_utc, blog_cache)
        yt_items = fetch_tab_youtube(tab, now_utc, channel_cache)
        merged = limit_per_source(rss_items + blog_items + yt_items, MAX_PER_SOURCE)
        all_tabs_data[tab["id"]] = merged

    save_json(CACHE_PATH, channel_cache)
    save_json(BLOG_CACHE_PATH, blog_cache)

    payload = {
        "updated_at": now_utc.astimezone(timezone(timedelta(hours=9))).isoformat(),
        "max_age_hours": MAX_AGE_HOURS,
        "max_per_source": MAX_PER_SOURCE,
        "market_topics_jp": [
            item["title"]
            for item in all_tabs_data.get("jp_stocks", [])
            if item["kind"] == "article"
        ][:3],
        "market_topics_us": [
            item["title"]
            for item in all_tabs_data.get("us_stocks", [])
            if item["kind"] == "article"
        ][:3],
        "tabs": all_tabs_data
    }
    save_json(OUTPUT_PATH, payload)
    print(f"Updated {OUTPUT_PATH} at {payload['updated_at']}")


if __name__ == "__main__":
    main()
