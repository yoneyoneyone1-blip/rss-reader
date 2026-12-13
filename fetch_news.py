import json
import re
import time
import urllib.request
from datetime import datetime, timezone, timedelta
import feedparser
from bs4 import BeautifulSoup
from deep_translator import GoogleTranslator

JST = timezone(timedelta(hours=9))

def get_youtube_rss_url(url):
    """YouTubeのチャンネルURL（ハンドル名含む）からRSSフィードURLを取得する"""
    if "feeds/videos.xml" in url:
        return url
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "Accept-Language": "ja,en-US;q=0.9,en;q=0.8"
            }
        )
        with urllib.request.urlopen(req, timeout=15) as res:
            html = res.read().decode("utf-8", errors="ignore")
            
        # 複数のパターンでchannel_idを検索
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

def is_english(text):
    """テキストが主に英語（ASCII文字中心）か判定する"""
    if not text:
        return False
    ascii_chars = sum(1 for c in text if ord(c) < 128)
    return (ascii_chars / len(text)) > 0.8

def translate_to_ja(text):
    """英語タイトルを日本語に翻訳する"""
    if not is_english(text):
        return text
    try:
        translated = GoogleTranslator(source='auto', target='ja').translate(text)
        return translated if translated else text
    except Exception as e:
        print(f"翻訳エラー ({text}): {e}")
        return text

def parse_date(entry):
    """エントリーの日時をJSTの文字列に整形する"""
    published = entry.get("published_parsed") or entry.get("updated_parsed")
    if published:
        dt = datetime(*published[:6], tzinfo=timezone.utc).astimezone(JST)
        return dt.strftime("%m/%d %H:%M"), dt.timestamp()
    now = datetime.now(JST)
    return now.strftime("%m/%d %H:%M"), now.timestamp()

def main():
    with open("sources.json", "r", encoding="utf-8") as f:
        data = json.load(f)

    categories = data if isinstance(data, list) else data.get("categories", [])
    output_categories = []

    for cat in categories:
        cat_name = cat.get("name", "")
        sources = cat.get("sources", [])
        articles = []

        for src in sources:
            src_title = src.get("title", "")
            src_url = src.get("url", "")
            if not src_url:
                continue

            # ロイター除外指定がある場合の念のためのガード
            if "reuters" in src_title.lower() or "reuters.com" in src_url.lower():
                continue

            feed_url = src_url
            is_yt = "youtube.com" in src_url or "youtu.be" in src_url
            if is_yt:
                resolved = get_youtube_rss_url(src_url)
                if not resolved:
                    print(f"スキップ（YouTube RSS変換失敗）: {src_title} - {src_url}")
                    continue
                feed_url = resolved

            try:
                # feedparserに直接URLを渡す（User-Agent指定付き）
                feed = feedparser.parse(
                    feed_url,
                    agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                )
                for entry in feed.entries[:15]:
                    raw_title = entry.get("title", "").strip()
                    link = entry.get("link", "").strip()
                    if not raw_title or not link:
                        continue

                    # 英語記事なら翻訳
                    title = translate_to_ja(raw_title) if not is_yt else raw_title
                    date_str, timestamp = parse_date(entry)

                    # ソース名の整形
                    display_source = src_title
                    if is_yt and feed.feed.get("title"):
                        yt_name = feed.feed.get("title")
                        handle_match = re.search(r'(@[\w-]+)', src_url)
                        handle = f" ({handle_match.group(1)})" if handle_match else ""
                        display_source = f"YouTube{handle} - {yt_name}"

                    articles.append({
                        "title": title,
                        "url": link,
                        "source": display_source,
                        "date": date_str,
                        "timestamp": timestamp
                    })
                time.sleep(0.5)
            except Exception as e:
                print(f"フィード取得エラー ({src_title}): {e}")

        # 新しい順にソートして重複除去
        articles.sort(key=lambda x: x["timestamp"], reverse=True)
        seen_urls = set()
        unique_articles = []
        for art in articles:
            if art["url"] not in seen_urls:
                seen_urls.add(art["url"])
                unique_articles.append(art)

        output_categories.append({
            "name": cat_name,
            "articles": unique_articles[:50]
        })

    result = {
        "updated_at": datetime.now(JST).strftime("%Y/%m/%d %H:%M"),
        "categories": output_categories
    }

    with open("news.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
