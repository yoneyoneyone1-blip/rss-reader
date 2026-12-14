import json
import datetime
import pytz
import feedparser
import requests
import yfinance as yf
from deep_translator import GoogleTranslator

JST = pytz.timezone('Asia/Tokyo')
NOW = datetime.datetime.now(JST)
TODAY_STR = NOW.strftime('%Y-%m-%d')

translator = GoogleTranslator(source='auto', target='ja')

def is_today(entry):
    """当日（JST）に公開された記事・動画かどうかを判定"""
    published = entry.get('published_parsed') or entry.get('updated_parsed')
    if not published:
        return True
    dt_utc = datetime.datetime(*published[:6], tzinfo=pytz.utc)
    dt_jst = dt_utc.astimezone(JST)
    return dt_jst.strftime('%Y-%m-%d') == TODAY_STR

def format_time(entry):
    published = entry.get('published_parsed') or entry.get('updated_parsed')
    if not published:
        return NOW.strftime('%Y-%m-%d %H:%M')
    dt_utc = datetime.datetime(*published[:6], tzinfo=pytz.utc)
    return dt_utc.astimezone(JST).strftime('%Y-%m-%d %H:%M')

def fetch_rss_items(urls, category, translate=False, youtube_only_today=False):
    items = []
    for source_name, url in urls:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:15]:
                is_yt = 'youtube.com' in url
                if is_yt and youtube_only_today and not is_today(entry):
                    continue
                
                title = entry.get('title', '').strip()
                link = entry.get('link', '')
                if not title or not link:
                    continue

                if translate:
                    try:
                        title = translator.translate(title)
                    except Exception:
                        pass

                items.append({
                    'category': category,
                    'source': source_name,
                    'title': title,
                    'link': link,
                    'date': format_time(entry),
                    'is_youtube': is_yt
                })
        except Exception as e:
            print(f"Error fetching {source_name}: {e}")
    # 日付の新しい順にソート
    items.sort(key=lambda x: x['date'], reverse=True)
    return items[:20]

def fetch_jp_indices():
    """日本株主要インデックス（日経平均・TOPIX等）を3ヶ月分取得"""
    result = {}
    tickers = {
        'nikkei': '^N225',
        'topix': '1306.T' # TOPIX連動ETFを代替指標として安定取得
    }
    for key, symbol in tickers.items():
        try:
            ticker = yf.Ticker(symbol)
            hist = ticker.history(period='3mo')
            dates = [d.strftime('%m/%d') for d in hist.index]
            closes = [round(float(c), 2) for c in hist['Close']]
            result[key] = {'dates': dates, 'values': closes}
        except Exception as e:
            print(f"Error fetching index {symbol}: {e}")
            result[key] = {'dates': [], 'values': []}
    return result

def fetch_fear_and_greed():
    """CNN Fear & Greed Index の取得"""
    try:
        headers = {'User-Agent': 'Mozilla/5.0'}
        r = requests.get('https://production.dataviz.cnn.io/index/fearandgreed/graphdata', headers=headers, timeout=10)
        data = r.json()
        score = round(data['fear_and_greed']['score'], 1)
        rating = data['fear_and_greed']['rating']
        return {'score': score, 'rating': rating}
    except Exception as e:
        print(f"Error fetching Fear & Greed: {e}")
        return {'score': '--', 'rating': '取得エラー'}

def main():
    # 1. 野球（カープ）ニュース＋YouTube
    carp_sources = [
        ('YouTube - カープ公式', 'https://www.youtube.com/feeds/videos.xml?channel_id=UCf_I02_L_iK3y3xO-M11m0w'),
        ('Googleニュース - カープ', 'https://news.google.com/rss/search?q=広島東洋カープ&hl=ja&gl=JP&ceid=JP:ja'),
    ]
    # 2. サッカー（サンフレッチェ）ニュース＋YouTube
    sanfrecce_sources = [
        ('YouTube - サンフレッチェ公式', 'https://www.youtube.com/feeds/videos.xml?channel_id=UC7_2_5-7M92C-gP_3f-gE6A'),
        ('Googleニュース - サンフレ', 'https://news.google.com/rss/search?q=サンフレッチェ広島&hl=ja&gl=JP&ceid=JP:ja'),
    ]
    # 3. 日向坂46 ニュース＋YouTube
    hinata_sources = [
        ('YouTube - 日向坂46公式', 'https://www.youtube.com/feeds/videos.xml?channel_id=UCR0V48DJyWbwEAdxLL5FjxA'),
        ('YouTube - 日向坂ちゃんねる', 'https://www.youtube.com/feeds/videos.xml?channel_id=UCOB2LRNpHSgjAuSN7D1uxMA'),
        ('Googleニュース - 日向坂46', 'https://news.google.com/rss/search?q=日向坂46&hl=ja&gl=JP&ceid=JP:ja'),
    ]
    # 4. 日本株ニュース
    jp_stock_sources = [
        ('株探ニュース', 'https://kabutan.jp/news/marketnews/?format=rss'),
        ('Yahoo!ファイナンス', 'https://news.yahoo.co.jp/rss/topics/business.xml'),
    ]
    # 5. 米国株ニュース（自動日本語翻訳）
    us_stock_sources = [
        ('Investing.com', 'https://www.investing.com/rss/news_25.rss'),
        ('CNBC Markets', 'https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258'),
    ]

    news_data = {
        'carp': fetch_rss_items(carp_sources, '野球（カープ）', translate=False, youtube_only_today=True),
        'sanfrecce': fetch_rss_items(sanfrecce_sources, 'サッカー（サンフレッチェ）', translate=False, youtube_only_today=True),
        'hinata': fetch_rss_items(hinata_sources, '日向坂46', translate=False, youtube_only_today=True),
        'jp_stock': fetch_rss_items(jp_stock_sources, '日本株', translate=False),
        'us_stock': fetch_rss_items(us_stock_sources, '米国株', translate=True),
    }

    output = {
        'updated_at': NOW.strftime('%Y-%m-%d %H:%M:%S JST'),
        'news': news_data,
        'jp_indices': fetch_jp_indices(),
        'fear_and_greed': fetch_fear_and_greed()
    }

    with open('data.json', 'w', encoding='utf-8') as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

if __name__ == '__main__':
    main()
