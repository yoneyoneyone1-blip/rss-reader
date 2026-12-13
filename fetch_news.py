import json
import os
from datetime import datetime, timezone, timedelta
import urllib.request
import urllib.parse
import feedparser
from deep_translator import GoogleTranslator

JST = timezone(timedelta(hours=9))
NOW_JST = datetime.now(JST)
TODAY_STR = NOW_JST.strftime("%Y-%m-%d")

TODAY_START_JST = NOW_JST.replace(hour=0, minute=0, second=0, microsecond=0)
PUBLISHED_AFTER_UTC = TODAY_START_JST.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

YOUTUBE_API_KEY = os.environ.get("YOUTUBE_API_KEY", "")


def translate_text(text):
    if not text:
        return ""
    try:
        return GoogleTranslator(source="auto", target="ja").translate(text[:1000])
    except Exception as e:
        print(f"Translation error: {e}")
        return text


def fetch_youtube_search_today(query, source_name):
    items = []
    if not YOUTUBE_API_KEY:
        print(f"Info: YOUTUBE_API_KEY is not set. Skipping API search for {query}")
        return items

    params = urllib.parse.urlencode({
        "part": "snippet",
        "q": query,
        "type": "video",
        "order": "date",
        "publishedAfter": PUBLISHED_AFTER_UTC,
        "maxResults": 15,
        "regionCode": "JP",
        "key": YOUTUBE_API_KEY
    })
    url = f"https://www.googleapis.com/youtube/v3/search?{params}"

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as res:
            data = json.loads(res.read().decode("utf-8"))
            for item in data.get("items", []):
                snippet = item.get("snippet", {})
                video_id = item.get("id", {}).get("videoId")
                pub_str = snippet.get("publishedAt", "")
                if not video_id or not pub_str:
                    continue

                pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00")).astimezone(JST)
                if pub_dt.strftime("%Y-%m-%d") != TODAY_STR:
                    continue

                items.append({
                    "title": snippet.get("title", ""),
                    "link": f"https://www.youtube.com/watch?v={video_id}",
                    "published": pub_dt.strftime("%Y-%m-%d %H:%M"),
                    "timestamp": pub_dt.timestamp(),
                    "source": f"{source_name} ({snippet.get('channelTitle', '')})",
                    "thumbnail": snippet.get("thumbnails", {}).get("medium", {}).get("url", ""),
                    "is_youtube": True
                })
    except Exception as e:
        print(f"YouTube search error ({query}): {e}")

    return items


def fetch_youtube_rss(url, source_name, today_only=True):
    items = []
    try:
        feed = feedparser.parse(url)
        for entry in feed.entries[:15]:
            pub_parsed = entry.get("published_parsed") or entry.get("updated_parsed")
            if not pub_parsed:
                continue
            pub_dt = datetime(*pub_parsed[:6], tzinfo=timezone.utc).astimezone(JST)

            # 当日投稿分のみに絞る場合
            if today_only and pub_dt.strftime("%Y-%m-%d") != TODAY_STR:
                continue

            video_id = entry.get("yt_videoid", "")
            thumb = f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg" if video_id else ""

            items.append({
                "title": entry.get("title", ""),
                "link": entry.get("link", ""),
                "published": pub_dt.strftime("%Y-%m-%d %H:%M"),
                "timestamp": pub_dt.timestamp(),
                "source": source_name,
                "thumbnail": thumb,
                "is_youtube": True
            })
    except Exception as e:
        print(f"YouTube RSS error ({url}): {e}")

    return items


def fetch_rss(url, source_name, do_translate=False):
    items = []
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as res:
            raw_xml = res.read()
        feed = feedparser.parse(raw_xml)

        for entry in feed.entries[:25]:
            pub_parsed = entry.get("published_parsed") or entry.get("updated_parsed")
            if pub_parsed:
                pub_dt = datetime(*pub_parsed[:6], tzinfo=timezone.utc).astimezone(JST)
            else:
                pub_dt = NOW_JST

            if (NOW_JST - pub_dt).total_seconds() > 86400:
                continue

            title = entry.get("title", "")
            if do_translate:
                title = translate_text(title)

            items.append({
                "title": title,
                "link": entry.get("link", ""),
                "published": pub_dt.strftime("%Y-%m-%d %H:%M"),
                "timestamp": pub_dt.timestamp(),
                "source": source_name,
                "is_youtube": False
            })
    except Exception as e:
        print(f"RSS error ({url}): {e}")

    return items


def fetch_index_quote(symbol, label):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?interval=1d&range=2d"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as res:
            data = json.loads(res.read().decode("utf-8"))
            meta = data["chart"]["result"][0]["meta"]
            price = meta.get("regularMarketPrice", 0)
            prev = meta.get("chartPreviousClose") or meta.get("previousClose", 0)
            diff = price - prev
            pct = (diff / prev * 100) if prev else 0
            return {
                "label": label,
                "price": round(price, 2),
                "diff": round(diff, 2),
                "pct": round(pct, 2)
            }
    except Exception as e:
        print(f"Index fetch error ({symbol}): {e}")
        return {"label": label, "price": "-", "diff": 0, "pct": 0}


def fetch_fear_and_greed():
    url = "https://production.dataviz.cnn.io/index/fearandgreed/graphdata"
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json",
            "Referer": "https://edition.cnn.com/"
        })
        with urllib.request.urlopen(req, timeout=10) as res:
            data = json.loads(res.read().decode("utf-8"))
            fg = data.get("fear_and_greed", {})
            hist = data.get("fear_and_greed_historical", {}).get("data", [])
            recent_points = [
                {
                    "date": datetime.fromtimestamp(p["x"] / 1000, tz=JST).strftime("%m/%d"),
                    "score": round(p["y"], 1)
                }
                for p in hist[-30:]
            ]
            return {
                "score": round(fg.get("score", 0), 1),
                "rating": fg.get("rating", ""),
                "previous_close": round(fg.get("previous_close", 0), 1),
                "history": recent_points
            }
    except Exception as e:
        print(f"Fear & Greed fetch error: {e}")
        return {"score": "-", "rating": "取得エラー", "previous_close": "-", "history": []}


def main():
    with open("sources.json", "r", encoding="utf-8") as f:
        config = json.load(f)

    output = {
        "updated_at": NOW_JST.strftime("%Y-%m-%d %H:%M JST"),
        "indices": {
            "nikkei": fetch_index_quote("^N225", "日経平均"),
            "nasdaq": fetch_index_quote("^IXIC", "NASDAQ"),
            "russell": fetch_index_quote("^RUT", "Russell 2000")
        },
        "fear_and_greed": fetch_fear_and_greed(),
        "categories": []
    }

    for cat in config.get("categories", []):
        cat_items = []
        do_translate = cat.get("translate", False)

        for src in cat.get("sources", []):
            src_type = src.get("type", "rss")
            if src_type == "youtube_search":
                cat_items.extend(fetch_youtube_search_today(src["query"], src["name"]))
            elif src_type == "youtube_rss":
                cat_items.extend(fetch_youtube_rss(src["url"], src["name"], today_only=True))
            elif src_type == "rss":
                cat_items.extend(fetch_rss(src["url"], src["name"], do_translate=do_translate))

        seen = set()
        unique_items = []
        for item in sorted(cat_items, key=lambda x: x["timestamp"], reverse=True):
            if item["link"] not in seen:
                seen.add(item["link"])
                unique_items.append(item)

        output["categories"].append({
            "id": cat["id"],
            "name": cat["name"],
            "items": unique_items[:60]
        })

    with open("news.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print("Successfully updated news.json")


if __name__ == "__main__":
    main()
