import json
import os
import feedparser
import yfinance as yf
from datetime import datetime, timezone, timedelta
from deep_translator import GoogleTranslator

DATA_FILE = "news.json"
JST = timezone(timedelta(hours=9))

# 既存データの読み込み（更新時に他カテゴリが0件になるのを防ぐ）
if os.path.exists(DATA_FILE):
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        try:
            existing_data = json.load(f)
            if not isinstance(existing_data, dict):
                existing_data = {}
        except json.JSONDecodeError:
            existing_data = {}
else:
    existing_data = {}

# カテゴリ別のRSSフィード設定
RSS_FEEDS = {
    "野球（カープ）": [
        "https://news.yahoo.co.jp/rss/topics/sports.xml"
    ],
    "サッカー（サンフレッチェ）": [
        "https://news.yahoo.co.jp/rss/topics/sports.xml"
    ],
    "日向坂46": [
        "https://www.hinatazaka46.com/s/official/news/rss"
    ],
    "日本株": [
        "https://finance.yahoo.co.jp/rss/news"
    ],
    "米国株": [
        "https://jp.investing.com/rss/news.rss",
        "https://www.cnbc.com/id/100003114/device/rss/rss.html"
    ]
}

translator = GoogleTranslator(source='auto', target='ja')

def is_mostly_english(text):
    ascii_chars = sum(1 for c in text if ord(c) < 128)
    return len(text) > 0 and (ascii_chars / len(text)) > 0.7

def fetch_and_merge():
    merged = existing_data.copy()
    
    for category, urls in RSS_FEEDS.items():
        new_items = []
        for url in urls:
            try:
                feed = feedparser.parse(url)
                for entry in feed.entries[:15]:
                    title = entry.get("title", "").strip()
                    if not title:
                        continue
                    
                    # 米国株カテゴリの英語タイトルを日本語に翻訳
                    if category == "米国株" and is_mostly_english(title):
                        try:
                            title = translator.translate(title)
                        except Exception:
                            pass
                    
                    new_items.append({
                        "title": title,
                        "link": entry.get("link", ""),
                        "source": feed.feed.get("title", ""),
                        "published": entry.get("published", datetime.now(JST).strftime("%Y-%m-%d %H:%M"))
                    })
            except Exception as e:
                print(f"Error fetching {url}: {e}")
        
        # 新しく取得できた場合のみ更新（取得失敗時は過去データを維持して0件を防ぐ）
        if new_items:
            seen_links = set()
            combined = []
            for item in new_items + merged.get(category, []):
                link = item.get("link", "")
                if link and link not in seen_links:
                    seen_links.add(link)
                    combined.append(item)
            merged[category] = combined[:40]

    # 日本株インデックス（日経225・TOPIX）と主要銘柄のヒートマップ用データ取得
    market_data = {"indices": {}, "heatmap": []}
    indices_map = {"日経平均株価": "^N225", "TOPIX": "1306.T"}
    for name, ticker in indices_map.items():
        try:
            hist = yf.Ticker(ticker).history(period="3mo")
            if not hist.empty:
                market_data["indices"][name] = {
                    "dates": hist.index.strftime("%m/%d").tolist(),
                    "prices": [round(float(p), 2) for p in hist["Close"].tolist()]
                }
        except Exception as e:
            print(f"Error fetching index {ticker}: {e}")

    # 日本市場ヒートマップ用（主要銘柄の騰落率）
    jp_tickers = {
        "トヨタ": "7203.T", "ソニーG": "6758.T", "三菱UFJ": "8306.T",
        "キーエンス": "6861.T", "東京エレクトロン": "8035.T", "ファーストリテイリング": "9983.T",
        "ソフトバンクG": "9984.T", "日立": "6501.T", "任天堂": "7974.T",
        "三井住友FG": "8316.T", "信越化学": "4063.T", "リクルート": "6098.T"
    }
    for name, code in jp_tickers.items():
        try:
            hist = yf.Ticker(code).history(period="2d")
            if len(hist) >= 2:
                prev, curr = float(hist["Close"].iloc[-2]), float(hist["Close"].iloc[-1])
                change = round(((curr - prev) / prev) * 100, 2)
                market_data["heatmap"].append({"name": name, "code": code, "change": change})
        except Exception as e:
            print(f"Error fetching stock {code}: {e}")

    merged["_market_jp"] = market_data
    merged["_updated_at"] = datetime.now(JST).strftime("%Y-%m-%d %H:%M:%S JST")

    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    fetch_and_merge()
