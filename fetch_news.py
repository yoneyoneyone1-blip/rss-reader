import json
import re
import time
import urllib.request
import urllib.error
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone, timedelta
import feedparser
from deep_translator import GoogleTranslator

JST = timezone(timedelta(hours=9))

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
    "Cache-Control": "no-cache"
}

YAHOO_DEFAULT_FEEDS = [
    ("Yahoo!ニュース・主要", "https://news.yahoo.co.jp/rss/topics/top-picks.xml"),
    ("Yahoo!ニュース・国内", "https://news.yahoo.co.jp/rss/topics/domestic.xml"),
    ("Yahoo!ニュース・国際", "https://news.yahoo.co.jp/rss/topics/world.xml"),
    ("Yahoo!ニュース・経済", "https://news.yahoo.co.jp/rss/topics/business.xml"),
    ("Yahoo!ニュース・エンタメ", "https://news.yahoo.co.jp/rss/topics/entertainment.xml"),
    ("Yahoo!ニュース・スポーツ", "https://news.yahoo.co.jp/rss/topics/sports.xml"),
    ("Yahoo!ニュース・IT", "https://news.yahoo.co.jp/rss/topics/it.xml"),
    ("Yahoo!ニュース・科学", "https://news.yahoo.co.jp/rss/topics/science.xml"),
]

def fetch_url_bytes(url, timeout=15):
    """ブロック回避用ヘッダー付きでURLの内容を取得する"""
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return res.read()

def get_youtube_rss_url(url):
    """YouTubeのチャンネルURL（ハンドル名含む）からRSSフィードURLを取得する"""
    if "feeds/videos.xml" in url:
        return url
    try:
        html = fetch_url_bytes(url, timeout=15).decode("utf-8", errors="ignore")
        patterns = [
            r'"externalId"\s*:\s*"(UC[\w-]+)"',
            r'"channelId"\s*:\s*"(UC[\w-]+)"',
            r'itemprop="identifier"\s+content="(UC[\w-]+)"',
            r'https://www\.youtube\.com/channel/(UC[\w-]+)'
        ]
        for pattern in patterns:
            match = re.search(pattern, html)
            if match:
                channel_id = match.group(1)
                return f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    except Exception as e:
        print(f"YouTube ID取得エラー ({url}): {e}")
    return None

def needs_translation(text):
    """日本語（ひらがな・カタカナ・漢字）がほとんど含まれない場合にTrueを返す"""
    if not text:
        return False
    jp_chars = re.findall(r'[\u3040-\u309F\u30A0-\u30FF\u4E00-\u9FFF]', text)
    # 全体の20%未満しか日本語文字がなければ英語等とみなして翻訳する
    return (len(jp_chars) / max(len(text), 1)) < 0.2

def translate_to_ja(text):
    """英語などのタイトルを日本語に翻訳する"""
    if not needs_translation(text):
        return text
    try:
        translated = GoogleTranslator(source='auto', target='ja').translate(text)
        time.sleep(0.15)
        return translated if translated else text
    except Exception as e:
        print(f"翻訳エラー ({text}): {e}")
        return text

def parse_entry_timestamp(entry):
    """エントリーの日時を確実にJSTのdatetimeとUNIXタイムスタンプ(float)に変換する"""
    dt = None
    published_parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if published_parsed:
        try:
            dt = datetime(*published_parsed[:6], tzinfo=timezone.utc).astimezone(JST)
        except Exception:
            dt = None

    if dt is None:
        raw_date = entry.get("published") or entry.get("updated") or entry.get("dc_date")
        if raw_date:
            try:
                parsed_dt = parsedate_to_datetime(raw_date)
                if parsed_dt.tzinfo is None:
                    parsed_dt = parsed_dt.replace(tzinfo=timezone.utc)
                dt = parsed_dt.astimezone(JST)
            except Exception:
                try:
                    iso_dt = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
                    if iso_dt.tzinfo is None:
                        iso_dt = iso_dt.replace(tzinfo=timezone.utc)
                    dt = iso_dt.astimezone(JST)
                except Exception:
                    dt = None

    if dt is None:
        # 日付が取れない記事は一番上に居座らないよう24時間前扱いにする
        dt = datetime.now(JST) - timedelta(hours=24)

    return dt.strftime("%m/%d %H:%M"), float(dt.timestamp())

def normalize_categories(raw_categories):
    """カテゴリ間の誤配置（例：サッカー内の投資家ぽんちょ）やYahoo!ニュース専用枠を整備する"""
    cat_map = {}
    ordered_names = []

    for cat in raw_categories:
        name = cat.get("name", "").strip()
        if not name:
            continue
        if name not in cat_map:
            cat_map[name] = []
            ordered_names.append(name)
        for src in cat.get("sources", []):
            cat_map[name].append(dict(src))

    # サッカーカテゴリに紛れ込んだ「ぽんちょ（投資家ぽんちょ）」を日本株へ移動
    jp_stock_key = next((k for k in ordered_names if "日本株" in k), None)
    for name in ordered_names:
        if "サッカー" in name:
            kept = []
            for src in cat_map[name]:
                title = src.get("title", "")
                url = src.get("url", "")
                if "ぽんちょ" in title or "ponchiyo" in url.lower():
                    if jp_stock_key:
                        cat_map[jp_stock_key].append(src)
                else:
                    kept.append(src)
            cat_map[name] = kept

    # Yahoo!ニュース専用タブが空の場合、公式トピックスRSSを自動補完
    yahoo_key = next((k for k in ordered_names if "yahoo" in k.lower()), None)
    if yahoo_key and len(cat_map[yahoo_key]) == 0:
        for y_title, y_url in YAHOO_DEFAULT_FEEDS:
            cat_map[yahoo_key].append({"title": y_title, "url": y_url})

    return [{"name": name, "sources": cat_map[name]} for name in ordered_names]

def fetch_feed_articles(src_title, src_url, is_yahoo_tab=False):
    """1つのソースから記事リストを取得する"""
    results = []
    if not src_url:
        return results

    # ロイター除外
    if "reuters" in src_title.lower() or "reuters.com" in src_url.lower():
        return results

    feed_url = src_url
    is_yt = "youtube.com" in src_url or "youtu.be" in src_url
    if is_yt:
        resolved = get_youtube_rss_url(src_url)
        if not resolved:
            print(f"スキップ（YouTube RSS変換失敗）: {src_title} - {src_url}")
            return results
        feed_url = resolved

    try:
        raw_bytes = fetch_url_bytes(feed_url, timeout=15)
        feed = feedparser.parse(raw_bytes)
    except Exception as e:
        print(f"HTTP取得エラー ({src_title} - {feed_url}): {e}")
        # フォールバックでfeedparser直接取得も試す
        feed = feedparser.parse(feed_url, agent=HEADERS["User-Agent"])

    entries = getattr(feed, "entries", [])
    if not entries:
        print(f"記事0件: {src_title} ({feed_url})")
        return results

    for entry in entries[:20]:
        raw_title = entry.get("title", "").strip()
        link = entry.get("link", "").strip()
        if not raw_title or not link:
            continue

        # 英語記事・英語タイトルなら日本語に翻訳
        title = translate_to_ja(raw_title)
        date_str, ts = parse_entry_timestamp(entry)

        display_source = src_title
        if is_yt and feed.feed.get("title"):
            yt_name = feed.feed.get("title")
            handle_match = re.search(r'(@[\w.-]+)', src_url)
            handle = f" ({handle_match.group(1)})" if handle_match else ""
            display_source = f"YouTube{handle} - {yt_name}"
        elif is_yahoo_tab and not display_source:
            display_source = "Yahoo!ニュース"

        results.append({
            "title": title,
            "url": link,
            "source": display_source,
            "date": date_str,
            "timestamp": ts
        })

    return results

def main():
    with open("sources.json", "r", encoding="utf-8") as f:
        data = json.load(f)

    raw_categories = data if isinstance(data, list) else data.get("categories", [])
    categories = normalize_categories(raw_categories)
    output_categories = []

    for cat in categories:
        cat_name = cat["name"]
        is_yahoo_tab = "yahoo" in cat_name.lower()
        all_articles = []

        for src in cat["sources"]:
            src_title = src.get("title", "")
            src_url = src.get("url", "")
            fetched = fetch_feed_articles(src_title, src_url, is_yahoo_tab=is_yahoo_tab)
            all_articles.extend(fetched)
            time.sleep(0.3)

        # 全ソースを混ぜた状態で、厳密にタイムスタンプ降順（新しい順）でソート
        all_articles.sort(key=lambda x: float(x.get("timestamp", 0)), reverse=True)

        # URLおよびタイトルの重複除去
        seen_urls = set()
        seen_titles = set()
        unique_articles = []
        for art in all_articles:
            if art["url"] in seen_urls or art["title"] in seen_titles:
                continue
            seen_urls.add(art["url"])
            seen_titles.add(art["title"])
            unique_articles.append(art)

        output_categories.append({
            "name": cat_name,
            "articles": unique_articles[:60]
        })

    result = {
        "updated_at": datetime.now(JST).strftime("%Y/%m/%d %H:%M"),
        "categories": output_categories
    }

    with open("news.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
