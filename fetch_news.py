import json
import time
import urllib.request
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone, timedelta
import feedparser

JST = timezone(timedelta(hours=9))

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ja,en-US;q=0.7,en;q=0.3",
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

CATEGORY_ORDER = [
    "日向坂46",
    "カープ・野球",
    "サッカー",
    "エンタメ",
    "政治・経済",
    "海外の反応",
    "日本株",
    "米国株",
    "Yahoo!ニュース"
]

def classify_category(title: str, source_name: str, default_category: str) -> str:
    text = f"{title} {source_name}"

    hinata_keywords = [
        "日向坂", "ひなたざか", "おひさま", "日向坂ちゃんねる",
        "正源司", "藤嶌", "小坂菜緒", "金村美玖", "丹生", "河田", "松田好花",
        "佐々木久美", "佐々木美玲", "加藤史帆", "齊藤京子", "上村ひなの",
        "高橋未来虹", "森本茉莉", "山口陽世", "石塚瑶季", "岸帆夏", "小西夏菜実",
        "清水理央", "竹内希来里", "平尾帆夏", "平岡海月", "宮地すみれ", "山下葉留花", "渡辺莉奈"
    ]
    if any(k in text for k in hinata_keywords):
        return "日向坂46"

    carp_keywords = [
        "カープ", "広島東洋", "新井監督", "マツダスタジアム", "プロ野球",
        "セ・リーグ", "パ・リーグ", "NPB", "侍ジャパン", "大谷翔平", "MLB"
    ]
    if any(k in text for k in carp_keywords):
        return "カープ・野球"

    soccer_keywords = [
        "サッカー", "サンフレッチェ", "Jリーグ", "J1", "J2", "J3",
        "日本代表", "森保", "W杯", "ワールドカップ", "プレミアリーグ",
        "ラリーガ", "ブンデスリーガ", "セリエA", "チャンピオンズリーグ",
        "鹿島アントラーズ", "浦和レッズ", "ヴィッセル神戸", "町田ゼルビア", "三笘", "久保建英"
    ]
    if any(k in text for k in soccer_keywords):
        return "サッカー"

    jp_stock_keywords = [
        "日本株", "日経平均", "TOPIX", "東証", "日本国債", "国債", "日本債券",
        "SBI日本高配当", "日本高配当", "配当株", "優待", "株主優待",
        "新NISA", "つみたてNISA", "NISA", "日銀", "植田総裁", "利上げ",
        "円安", "円高", "為替", "ドル円", "ニデック", "トヨタ", "ソフトバンク",
        "NTT", "三菱UFJ", "三井住友", "半導体株", "日本経済"
    ]
    if any(k in text for k in jp_stock_keywords):
        return "日本株"

    us_stock_keywords = [
        "米国株", "アメリカ株", "S&P500", "S&P 500", "NASDAQ", "ナスダック",
        "NYダウ", "ダウ平均", "FOMC", "FRB", "パウエル", "米国債", "米金利",
        "NVIDIA", "エヌビディア", "Apple", "アップル", "Microsoft", "マイクロソフト",
        "Tesla", "テスラ", "Amazon", "Meta", "Google", "Alphabet", "AI半導体",
        "Stocks", "Wall Street", "Fed", "Yahoo Finance", "CNBC", "Investing.com"
    ]
    if any(k in text for k in us_stock_keywords):
        return "米国株"

    if default_category == "日向坂46":
        return "日本株"

    return default_category

def fetch_url_bytes(url: str, timeout: int = 15) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()

def parse_timestamp(entry) -> float:
    for attr in ("published_parsed", "updated_parsed"):
        val = getattr(entry, attr, None)
        if val:
            try:
                dt = datetime(*val[:6], tzinfo=timezone.utc)
                return dt.timestamp()
            except Exception:
                pass
    for attr in ("published", "updated"):
        val = getattr(entry, attr, None)
        if val:
            try:
                dt = parsedate_to_datetime(val)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.timestamp()
            except Exception:
                pass
    return time.time()

def format_dt(ts: float) -> str:
    dt = datetime.fromtimestamp(ts, tz=JST)
    return dt.strftime("%m/%d %H:%M")

def fetch_feed_articles(src_url: str, src_name: str, is_yahoo: bool = False) -> list:
    results = []
    if not src_url or not isinstance(src_url, str):
        return results
    try:
        raw = fetch_url_bytes(src_url)
        feed = feedparser.parse(raw)
        for entry in feed.entries[:20]:
            title = getattr(entry, "title", "").strip()
            link = getattr(entry, "link", "").strip()
            if not title or not link:
                continue
            ts = parse_timestamp(entry)
            results.append({
                "title": title,
                "url": link,
                "source": src_name,
                "published": format_dt(ts),
                "timestamp": ts,
                "is_yahoo": is_yahoo
            })
    except Exception as e:
        print(f"Fetch error ({src_name} / {src_url}): {e}")
    return results

def extract_sources(raw_data) -> list:
    extracted = []
    if isinstance(raw_data, dict):
        if "categories" in raw_data and isinstance(raw_data["categories"], list):
            for cat_obj in raw_data["categories"]:
                if isinstance(cat_obj, dict):
                    cat_name = cat_obj.get("name", "政治・経済")
                    src_list = cat_obj.get("sources", [])
                    if isinstance(src_list, list):
                        for item in src_list:
                            if isinstance(item, dict):
                                extracted.append({
                                    "name": item.get("title") or item.get("name") or cat_name,
                                    "url": item.get("url", ""),
                                    "category": cat_name
                                })
                            elif isinstance(item, str):
                                extracted.append({
                                    "name": cat_name,
                                    "url": item,
                                    "category": cat_name
                                })
        else:
            for cat_name, items in raw_data.items():
                if not isinstance(items, list):
                    continue
                for item in items:
                    if isinstance(item, dict):
                        extracted.append({
                            "name": item.get("title") or item.get("name") or cat_name,
                            "url": item.get("url", ""),
                            "category": item.get("category", cat_name)
                        })
                    elif isinstance(item, str):
                        extracted.append({
                            "name": cat_name,
                            "url": item,
                            "category": cat_name
                        })
    elif isinstance(raw_data, list):
        for item in raw_data:
            if isinstance(item, dict):
                extracted.append({
                    "name": item.get("title") or item.get("name") or "その他",
                    "url": item.get("url", ""),
                    "category": item.get("category", "政治・経済")
                })
            elif isinstance(item, str):
                extracted.append({
                    "name": "その他",
                    "url": item,
                    "category": "政治・経済"
                })
    return extracted

def main():
    with open("sources.json", "r", encoding="utf-8") as f:
        raw_sources = json.load(f)

    normalized_sources = extract_sources(raw_sources)
    categorized = {cat: [] for cat in CATEGORY_ORDER}
    seen_urls = set()

    for src in normalized_sources:
        src_url = src["url"]
        src_name = src["name"]
        default_cat = src["category"]

        articles = fetch_feed_articles(src_url, src_name, is_yahoo=False)
        for art in articles:
            if art["url"] in seen_urls:
                continue
            seen_urls.add(art["url"])

            final_cat = classify_category(art["title"], src_name, default_cat)
            if final_cat not in categorized:
                categorized[final_cat] = []
            categorized[final_cat].append(art)

    for y_name, y_url in YAHOO_DEFAULT_FEEDS:
        articles = fetch_feed_articles(y_url, y_name, is_yahoo=True)
        for art in articles:
            if art["url"] in seen_urls:
                continue
            seen_urls.add(art["url"])
            categorized["Yahoo!ニュース"].append(art)

    categories_list = []
    for cat in CATEGORY_ORDER:
        items = categorized.get(cat, [])
        items.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
        categories_list.append({
            "name": cat,
            "articles": items[:60]
        })

    output = {
        "updated_at": datetime.now(JST).strftime("%Y/%m/%d %H:%M"),
        "categories": categories_list
    }

    with open("news.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print("Update completed successfully.")

if __name__ == "__main__":
    main()
