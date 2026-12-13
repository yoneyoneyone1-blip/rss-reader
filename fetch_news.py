import json
import re
import time
from datetime import datetime, timezone, timedelta
from urllib.parse import urljoin
import urllib.request
import feedparser

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
}

def fetch_html(url, timeout=15):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return res.read().decode("utf-8", errors="ignore")

def resolve_feed_url(url):
    # 1. YouTubeの通常URLをRSSフィードURLに変換
    if "youtube.com/" in url and "/feeds/videos.xml" not in url:
        # すでに /channel/UC... の場合
        m = re.search(r"youtube\.com/channel/(UC[\w-]+)", url)
        if m:
            return f"https://www.youtube.com/feeds/videos.xml?channel_id={m.group(1)}"
        # @ハンドル名などの場合はHTMLからchannelIdを抽出
        try:
            html = fetch_html(url)
            m = re.search(r'"channelId":"(UC[\w-]+)"', html)
            if not m:
                m = re.search(r'itemprop="identifier" content="(UC[\w-]+)"', html)
            if m:
                return f"https://www.youtube.com/feeds/videos.xml?channel_id={m.group(1)}"
        except Exception as e:
            print(f"  [YouTube ID取得失敗] {url} -> {e}")
            return url

    # 2. すでにRSSっぽいURLならそのまま返す
    if any(ext in url.lower() for ext in [".xml", ".rdf", "/rss", "/feed", "feeds/videos.xml"]):
        return url

    # 3. 通常のブログ・サイトURLの場合はHTMLからRSSリンクを自動検出
    try:
        html = fetch_html(url)
        m = re.search(r'<link[^>]+type=["\']application/(?:rss|atom)\+xml["\'][^>]+href=["\']([^"\']+)["\']', html, re.I)
        if not m:
            m = re.search(r'<link[^>]+href=["\']([^"\']+)["\'][^>]+type=["\']application/(?:rss|atom)\+xml["\']', html, re.I)
        if m:
            return urljoin(url, m.group(1))
    except Exception:
        pass

    return url

def parse_date(entry):
    if hasattr(entry, "published_parsed") and entry.published_parsed:
        return time.mktime(entry.published_parsed)
    if hasattr(entry, "updated_parsed") and entry.updated_parsed:
        return time.mktime(entry.updated_parsed)
    return 0

def main():
    with open("sources.json", "r", encoding="utf-8") as f:
        config = json.load(f)

    jst = timezone(timedelta(hours=9))
    now_str = datetime.now(jst).strftime("%Y/%m/%d %H:%M")
    output = {
        "updated_at": now_str,
        "categories": []
    }

    total_items = 0

    for cat in config.get("categories", []):
        cat_name = cat["name"]
        print(f"\n=== カテゴリー: {cat_name} ===")
        articles = []

        for src in cat.get("sources", []):
            title = src["title"]
            raw_url = src["url"]
            feed_url = resolve_feed_url(raw_url)

            try:
                # タイムアウト対策でurllib経由で取得してからfeedparserに渡す
                xml_data = fetch_html(feed_url, timeout=15)
                feed = feedparser.parse(xml_data)

                count = 0
                for entry in feed.entries[:15]:
                    link = entry.get("link", "")
                    item_title = entry.get("title", "").strip()
                    if not link or not item_title:
                        continue

                    ts = parse_date(entry)
                    pub_str = ""
                    if ts > 0:
                        pub_str = datetime.fromtimestamp(ts, jst).strftime("%m/%d %H:%M")

                    articles.append({
                        "title": item_title,
                        "link": link,
                        "source": title,
                        "published": pub_str,
                        "timestamp": ts
                    })
                    count += 1

                status = "成功" if count > 0 else "0件（RSS非対応または記事なし）"
                print(f"  [{status}] {title} ({count}件) -> {feed_url}")
                total_items += count

            except Exception as e:
                print(f"  [取得エラー] {title} -> {feed_url} ({e})")

        # 新しい順に並び替え
        articles.sort(key=lambda x: x["timestamp"], reverse=True)
        output["categories"].append({
            "name": cat_name,
            "articles": articles
        })

    with open("news.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\n完了！合計 {total_items} 件を news.json に保存しました。")

if __name__ == "__main__":
    main()
