import json
import re
from datetime import datetime, timezone, timedelta
import feedparser

# ---------------------------------------------------------
# 1. キーワードによる強制カテゴリ判定ロジック（最優先ルール）
# ---------------------------------------------------------
def classify_category(title: str, source_name: str, default_category: str) -> str:
    text = f"{title} {source_name}"

    # 【最優先1】日向坂46（純粋な日向坂・坂道関連のみを通し、投資系の誤爆を防ぐ）
    hinata_keywords = [
        "日向坂", "ひなたざか", "おひさま", "日向坂ちゃんねる",
        "正源司", "藤嶌", "小坂菜緒", "金村美玖", "丹生", "河田", "松田好花",
        "佐々木久美", "佐々木美玲", "加藤史帆", "齊藤京子", "上村ひなの",
        "高橋未来虹", "森本茉莉", "山口陽世", "石塚瑶季", "岸帆夏", "小西夏菜実",
        "清水理央", "竹内希来里", "平尾帆夏", "平岡海月", "宮地すみれ", "山下葉留花", "渡辺莉奈"
    ]
    if any(k in text for k in hinata_keywords):
        return "日向坂46"

    # 【最優先2】カープ・野球
    carp_keywords = [
        "カープ", "広島東洋", "新井監督", "マツダスタジアム", "プロ野球",
        "セ・リーグ", "パ・リーグ", "NPB", "侍ジャパン", "大谷翔平", "MLB"
    ]
    if any(k in text for k in carp_keywords):
        return "カープ・野球"

    # 【最優先3】サッカー（政治・経済や他の枠に紛れ込むのを防ぐ）
    soccer_keywords = [
        "サッカー", "サンフレッチェ", "Jリーグ", "J1", "J2", "J3",
        "日本代表", "森保", "W杯", "ワールドカップ", "プレミアリーグ",
        "ラリーガ", "ブンデスリーガ", "セリエA", "チャンピオンズリーグ",
        "鹿島アントラーズ", "浦和レッズ", "ヴィッセル神戸", "町田ゼルビア", "三笘", "久保建英"
    ]
    if any(k in text for k in soccer_keywords):
        return "サッカー"

    # 【最優先4】日本株・日本債券・国内投信（米国株や日向坂枠に紛れるのを防ぐ）
    jp_stock_keywords = [
        "日本株", "日経平均", "TOPIX", "東証", "日本国債", "国債", "日本債券",
        "SBI日本高配当", "日本高配当", "配当株", "優待", "株主優待",
        "新NISA", "つみたてNISA", "NISA", "日銀", "植田総裁", "利上げ",
        "円安", "円高", "為替", "ドル円", "ニデック", "トヨタ", "ソフトバンク",
        "NTT", "三菱UFJ", "三井住友", "半導体株", "日本経済"
    ]
    if any(k in text for k in jp_stock_keywords):
        return "日本株"

    # 【最優先5】米国株（英語記事や米国市場・指数関連）
    us_stock_keywords = [
        "米国株", "アメリカ株", "S&P500", "S&P 500", "NASDAQ", "ナスダック",
        "NYダウ", "ダウ平均", "FOMC", "FRB", "パウエル", "米国債", "米金利",
        "NVIDIA", "エヌビディア", "Apple", "アップル", "Microsoft", "マイクロソフト",
        "Tesla", "テスラ", "Amazon", "Meta", "Google", "Alphabet", "AI半導体",
        "Stocks", "Wall Street", "Fed", "Yahoo Finance", "CNBC", "Investing.com"
    ]
    if any(k in text for k in us_stock_keywords):
        return "米国株"

    # どの強制キーワードにも当てはまらない場合、元のソース設定カテゴリを使う
    # ただし、投資系YouTubeチャンネルが「日向坂46」に設定されていた場合の安全装置
    if default_category == "日向坂46":
        return "日本株"

    return default_category


# ---------------------------------------------------------
# 2. フィード取得と振り分け実行処理
# ---------------------------------------------------------
def main():
    with open("sources.json", "r", encoding="utf-8") as f:
        sources = json.load(f)

    # カテゴリごとの格納箱（フロントエンドのタブ名と一致させる）
    categorized_news = {
        "日向坂46": [],
        "カープ・野球": [],
        "サッカー": [],
        "エンタメ": [],
        "政治・経済": [],
        "海外の反応": [],
        "日本株": [],
        "米国株": [],
        "Yahoo!ニュース": []
    }

    seen_urls = set()
    jst = timezone(timedelta(hours=9))

    for src in sources:
        url = src.get("url")
        source_name = src.get("name", "")
        default_cat = src.get("category", "政治・経済")

        if not url:
            continue

        feed = feedparser.parse(url)
        for entry in feed.entries[:15]:  # 1ソースあたり最新15件まで取得
            link = entry.get("link", "")
            title = entry.get("title", "").strip()

            if not link or not title or link in seen_urls:
                continue
            seen_urls.add(link)

            # 日付の整形
            published_str = ""
            if hasattr(entry, "published_parsed") and entry.published_parsed:
                dt = datetime(*entry.published_parsed[:6], tzinfo=timezone.utc).astimezone(jst)
                published_str = dt.strftime("%m/%d %H:%M")

            # キーワード最優先で最終カテゴリを決定
            final_cat = classify_category(title, source_name, default_cat)

            if final_cat not in categorized_news:
                categorized_news[final_cat] = []

            categorized_news[final_cat].append({
                "title": title,
                "url": link,
                "source": source_name,
                "published": published_str
            })

    # 各カテゴリ内で新しい順に並べ替え（日付文字列がある場合）
    for cat in categorized_news:
        categorized_news[cat].sort(key=lambda x: x["published"], reverse=True)

    output = {
        "updated_at": datetime.now(jst).strftime("%Y/%m/%d %H:%M"),
        "categories": categorized_news
    }

    with open("news.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print("ニュースの取得とカテゴリ振り分けが完了しました。")

if __name__ == "__main__":
    main()
