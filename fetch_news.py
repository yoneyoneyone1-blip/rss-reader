import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
import email.utils

JST = timezone(timedelta(hours=9))

def fetch_url(url):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
    )
    with urllib.request.urlopen(req, timeout=15) as res:
        return res.read().decode("utf-8", errors="ignore")

def resolve_youtube_rss(url):
    """YouTubeのURLからRSSフィードURLを特定する"""
    if "feeds/videos.xml" in url:
        return url
    if "channel_id=" in url:
        cid = url.split("channel_id=")[1].split("&")[0]
        return f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
    if "/channel/" in url:
        cid = url.split("/channel/")[1].split("/")[0].split("?")[0]
        return f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
    
    # @ハンドル名などの場合はHTMLからchannelIdを抽出
    try:
        html = fetch_url(url)
        match = re.search(r'"channelId":"(UC[\w-]+)"', html)
        if not match:
            match = re.search(r'itemprop="identifier" content="(UC[\w-]+)"', html)
        if match:
            return f"https://www.youtube.com/feeds/videos.xml?channel_id={match.group(1)}"
    except Exception as e:
        print(f"YouTubeチャンネルIDの取得に失敗 ({url}): {e}")
    return url

def parse_date(date_str):
    if not date_str:
        return datetime.now(JST)
    try:
        # ISO 8601形式 (Atom / YouTube)
        dt = datetime.fromisoformat(date_str.replace("Z", "+00:00"))
        return dt.astimezone(JST)
    except ValueError:
        pass
    try:
        # RFC 2822形式 (RSS 2.0)
        dt = email.utils.parsedate_to_datetime(date_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(JST)
    except Exception:
        return datetime.now(JST)

def parse_feed(xml_text, source_name, category):
    items = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        print(f"XMLパースエラー ({source_name}): {e}")
        return items

    # RSS 2.0 (<item>)
    for item in root.findall(".//item"):
        title = item.findtext("title") or "無題"
        link = item.findtext("link") or ""
        pub_date = item.findtext("pubDate") or item.findtext("{http://purl.org/dc/elements/1.1/}date")
        dt = parse_date(pub_date)
        items.append({
            "title": title.strip(),
            "link": link.strip(),
            "source": source_name,
            "category": category,
            "published": dt.strftime("%Y-%m-%d %H:%M"),
            "timestamp": int(dt.timestamp())
        })

    # Atom / YouTube (<entry>)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for entry in root.findall(".//atom:entry", ns) or root.findall(".//entry"):
        title_el = entry.find("atom:title", ns) if entry.find("atom:title", ns) is not None else entry.find("title")
        title = title_el.text if title_el is not None and title_el.text else "無題"
        
        link = ""
        for link_el in entry.findall("atom:link", ns) or entry.findall("link"):
            if link_el.attrib.get("rel") in (None, "alternate"):
                link = link_el.attrib.get("href", "")
                break
                
        pub_el = entry.find("atom:published", ns) or entry.find("published") or entry.find("atom:updated", ns) or entry.find("updated")
        pub_date = pub_el.text if pub_el is not None else ""
        dt = parse_date(pub_date)
        
        items.append({
            "title": title.strip(),
            "link": link.strip(),
            "source": source_name,
            "category": category,
            "published": dt.strftime("%Y-%m-%d %H:%M"),
            "timestamp": int(dt.timestamp())
        })

    return items

def extract_sources(data):
    """どんな形式のsources.jsonでも柔軟にURLと名前を抜き出す"""
    sources = []
    if isinstance(data, list):
        for entry in data:
            if isinstance(entry, str):
                sources.append({"name": entry, "url": entry, "category": "一般"})
            elif isinstance(entry, dict):
                url = entry.get("url") or entry.get("rss") or entry.get("feed") or entry.get("link")
                name = entry.get("name") or entry.get("title") or url
                cat = entry.get("category") or entry.get("type") or "一般"
                if url:
                    sources.append({"name": name, "url": url, "category": cat})
    elif isinstance(data, dict):
        for key, val in data.items():
            if isinstance(val, list):
                for entry in val:
                    if isinstance(entry, str):
                        sources.append({"name": entry, "url": entry, "category": key})
                    elif isinstance(entry, dict):
                        url = entry.get("url") or entry.get("rss") or entry.get("feed") or entry.get("link")
                        name = entry.get("name") or entry.get("title") or url
                        if url:
                            sources.append({"name": name, "url": url, "category": key})
    return sources

def main():
    if not os.path.exists("sources.json"):
        print("sources.json が見つかりません")
        return

    with open("sources.json", "r", encoding="utf-8") as f:
        raw_sources = json.load(f)

    sources = extract_sources(raw_sources)
    all_items = []

    for src in sources:
        url = src["url"]
        name = src["name"]
        cat = src["category"]

        if "youtube.com" in url or "youtu.be" in url:
            url = resolve_youtube_rss(url)
            if cat == "一般":
                cat = "YouTube"

        print(f"取得中: {name} -> {url}")
        try:
            xml_text = fetch_url(url)
            items = parse_feed(xml_text, name, cat)
            print(f"  -> {len(items)} 件取得")
            all_items.extend(items[:10])  # 各ソース最新10件まで
        except Exception as e:
            print(f"  -> 取得エラー ({name}): {e}")

    # 新しい順に並び替え（重複URLは除外）
    all_items.sort(key=lambda x: x["timestamp"], reverse=True)
    seen_links = set()
    unique_items = []
    for item in all_items:
        if item["link"] and item["link"] not in seen_links:
            seen_links.add(item["link"])
            unique_items.append(item)

    os.makedirs("data", exist_ok=True)
    output = {
        "updated_at": datetime.now(JST).strftime("%Y-%m-%d %H:%M:%S JST"),
        "items": unique_items[:150]
    }

    with open("data/news.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print(f"完了: 合計 {len(unique_items[:150])} 件を data/news.json に保存しました。")

if __name__ == "__main__":
    main()
