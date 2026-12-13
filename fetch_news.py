import json
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from deep_translator import GoogleTranslator

JST = timezone(timedelta(hours=9))
NOW = datetime.now(JST)

def translate_to_ja(text):
    if not text:
        return text
    try:
        return GoogleTranslator(source='auto', target='ja').translate(text)
    except Exception as e:
        print(f"Translate error: {e}")
        return text

def parse_dt_jst(pub_date_str):
    try:
        dt = parsedate_to_datetime(pub_date_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(JST)
    except Exception:
        return NOW

def is_today(dt_jst):
    return dt_jst >= (NOW - timedelta(hours=24))

def fetch_youtube_rss(item):
    results = []
    query_encoded = urllib.parse.quote(item["query"])
    url = f"https://news.google.com/rss/search?q={query_encoded}+site:youtube.com+when:1d&hl=ja&gl=JP&ceid=JP:ja"
    
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            xml_data = res.read()
        root = ET.fromstring(xml_data)
        
        for entry in root.findall(".//item"):
            title = entry.findtext("title", "").strip()
            link = entry.findtext("link", "").strip()
            pub_date = entry.findtext("pubDate", "").strip()
            dt_jst = parse_dt_jst(pub_date)
            
            if not any(word in title for word in item.get("must_include", [])):
                continue
            if any(word in title for word in item.get("exclude", [])):
                continue
            if not is_today(dt_jst):
                continue
                
            results.append({
                "category": item["category"],
                "source": "YouTube",
                "title": title.replace(" - YouTube", ""),
                "url": link,
                "published": dt_jst.strftime("%Y-%m-%d %H:%M"),
                "_ts": dt_jst.timestamp()
            })
    except Exception as e:
        print(f"YouTube fetch error ({item['category']}): {e}")
    return results

def fetch_rss_feed(item):
    results = []
    req = urllib.request.Request(item["url"], headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            xml_data = res.read()
        root = ET.fromstring(xml_data)
        
        for entry in root.findall(".//item")[:20]:
            title = entry.findtext("title", "").strip()
            link = entry.findtext("link", "").strip()
            pub_date = entry.findtext("pubDate", "").strip()
            dt_jst = parse_dt_jst(pub_date)

            if not is_today(dt_jst):
                continue
            
            if item.get("translate", False) and title:
                title = translate_to_ja(title)
            else:
                # Google News経由のタイトル末尾の媒体名を整理
                for suffix in [" - Yahoo!ファイナンス", " - 株探ニュース", " - かぶたん"]:
                    if title.endswith(suffix):
                        title = title[:-len(suffix)]
                    
            results.append({
                "category": item["category"],
                "source": item["name"],
                "title": title,
                "url": link,
                "published": dt_jst.strftime("%Y-%m-%d %H:%M"),
                "_ts": dt_jst.timestamp()
            })
    except Exception as e:
        print(f"RSS fetch error ({item['name']}): {e}")
    return results

def main():
    with open("sources.json", "r", encoding="utf-8") as f:
        sources = json.load(f)
        
    items = []
    for yt in sources.get("youtube", []):
        items.extend(fetch_youtube_rss(yt))
        
    for rss in sources.get("rss", []):
        items.extend(fetch_rss_feed(rss))

    # 全ジャンルを新着順にソート（「すべて」タブで全ジャンルが混ざるようにする）
    items.sort(key=lambda x: x.get("_ts", 0), reverse=True)
    for item in items:
        item.pop("_ts", None)
        
    output = {
        "updated_at": NOW.strftime("%Y-%m-%d %H:%M:%S JST"),
        "items": items
    }
    
    with open("news.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
