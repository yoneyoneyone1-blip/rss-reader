import json
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from deep_translator import GoogleTranslator

JST = timezone(timedelta(hours=9))
NOW = datetime.now(JST)

translator = GoogleTranslator(source='en', target='ja')

def is_today(pub_date_str):
    try:
        dt = parsedate_to_datetime(pub_date_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt_jst = dt.astimezone(JST)
        return dt_jst >= (NOW - timedelta(hours=24))
    except Exception:
        return True

def format_pub_date(pub_date_str):
    try:
        dt = parsedate_to_datetime(pub_date_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(JST).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return pub_date_str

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
            
            if not any(word in title for word in item.get("must_include", [])):
                continue
            if any(word in title for word in item.get("exclude", [])):
                continue
            if not is_today(pub_date):
                continue
                
            results.append({
                "source": f"YouTube ({item['category']})",
                "title": title.replace(" - YouTube", ""),
                "link": link,
                "url": link,
                "published": format_pub_date(pub_date),
                "date": format_pub_date(pub_date)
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
            
            if item.get("translate", False) and title:
                try:
                    title = translator.translate(title)
                except Exception:
                    pass
                    
            formatted_date = format_pub_date(pub_date)
            results.append({
                "source": item["name"],
                "title": title,
                "link": link,
                "url": link,
                "published": formatted_date,
                "date": formatted_date
            })
    except Exception as e:
        print(f"RSS fetch error ({item['name']}): {e}")
    return results

def main():
    with open("sources.json", "r", encoding="utf-8") as f:
        sources = json.load(f)
        
    categories = {}
    
    for yt in sources.get("youtube", []):
        cat = yt["category"]
        categories.setdefault(cat, [])
        categories[cat].extend(fetch_youtube_rss(yt))
        
    for rss in sources.get("rss", []):
        cat = rss["category"]
        categories.setdefault(cat, [])
        categories[cat].extend(fetch_rss_feed(rss))
        
    output = {
        "updated_at": NOW.strftime("%Y-%m-%d %H:%M:%S JST"),
        "categories": categories
    }
    
    with open("news.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
