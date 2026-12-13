import json
import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
import html

JST = timezone(timedelta(hours=9))

# 除外したいソース名（部分一致で除外）
EXCLUDE_SOURCES = ["Reuters"]

def clean_html(raw_html):
    if not raw_html:
        return ""
    cleanr = re.compile('<.*?>')
    cleantext = re.sub(cleanr, '', raw_html)
    return html.unescape(cleantext).strip()

def translate_to_ja(text):
    """英語が含まれるタイトルをGoogle翻訳API（無料エンドポイント）で日本語化"""
    if not text:
        return text
    # 日本語（ひらがな・カタカナ・漢字）が一定割合含まれていれば翻訳しない
    ja_chars = len(re.findall(r'[\u3040-\u309F\u30A0-\u30FF\u4E00-\u9FFF]', text))
    if ja_chars > len(text) * 0.2:
        return text
    try:
        encoded = urllib.parse.quote(text)
        url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=ja&dt=t&q={encoded}"
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=10) as res:
            data = json.loads(res.read().decode('utf-8'))
            translated = "".join([part[0] for part in data[0] if part[0]])
            return translated if translated else text
    except Exception as e:
        print(f"  [翻訳スキップ] {e}")
        return text

def encode_url_safely(url):
    """日本語を含むURLを正しくパーセントエンコードする"""
    parts = urllib.parse.urlsplit(url)
    path = urllib.parse.quote(parts.path, safe='/:@!$&\'()*+,;=')
    query = urllib.parse.quote(parts.query, safe='=&?/:@!$\'()*+,;')
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, path, query, parts.fragment))

def fetch_url(url):
    safe_url = encode_url_safely(url)
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "application/rss+xml, application/xml, application/atom+xml, text/xml, text/html, */*;q=0.8",
        "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
        "Referer": "https://www.google.com/"
    }
    req = urllib.request.Request(safe_url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as res:
        raw = res.read()
        for enc in ['utf-8', 'cp932', 'euc-jp', 'iso-2022-jp']:
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode('utf-8', errors='replace')

def parse_date(date_str):
    if not date_str:
        return datetime.now(JST)
    date_str = date_str.strip()
    try:
        dt = parsedate_to_datetime(date_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(JST)
    except Exception:
        pass
    try:
        # ISO 8601形式 (2026-12-13T12:00:00+09:00 など)
        iso_str = date_str.replace('Z', '+00:00')
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(JST)
    except Exception:
        return datetime.now(JST)

def parse_feed_items(xml_text, source_name, category, is_youtube=False):
    items = []
    # 不正な制御文字を除去
    xml_text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', xml_text)
    
    # まずは標準XMLパースを試みる
    try:
        root = ET.fromstring(xml_text)
        # RSS 2.0 / RDF (Livedoorブログ等はRDF形式が多い)
        entries = root.findall('.//item') + root.findall('.//{http://purl.org/rss/1.0/}item')
        # Atom (YouTube, Feedlyの一部)
        if not entries:
            entries = root.findall('.//{http://www.w3.org/2005/Atom}entry') + root.findall('.//entry')

        for entry in entries[:30]:
            title = ""
            link = ""
            pub_date = ""

            for child in entry:
                tag = child.tag.split('}')[-1]
                if tag == 'title' and child.text:
                    title = clean_html(child.text)
                elif tag == 'link':
                    if child.attrib.get('href'):
                        link = child.attrib['href']
                    elif child.text:
                        link = child.text.strip()
                elif tag in ('pubDate', 'published', 'updated', 'date') and child.text:
                    pub_date = child.text.strip()

            if title and link:
                dt = parse_date(pub_date)
                items.append({
                    "title": title,
                    "link": link,
                    "source": source_name,
                    "category": category,
                    "type": "YouTube" if is_youtube else "記事",
                    "published": dt.strftime('%Y-%m-%d %H:%M'),
                    "timestamp": dt.timestamp()
                })
        if items:
            return items
    except Exception:
        pass

    # フォールバック：XML構造が壊れている場合（Livedoorや古いRSS対策）の正規表現抽出
    item_blocks = re.findall(r'<(?:item|entry)[^>]*>(.*?)</(?:item|entry)>', xml_text, re.DOTALL | re.IGNORECASE)
    for block in item_blocks[:30]:
        t_match = re.search(r'<title[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>', block, re.DOTALL | re.IGNORECASE)
        l_match = re.search(r'<link[^>]*href=["\']([^"\']+)["\']', block, re.IGNORECASE)
        if not l_match:
            l_match = re.search(r'<link[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</link>', block, re.DOTALL | re.IGNORECASE)
        d_match = re.search(r'<(?:pubDate|published|updated|dc:date)[^>]*>(.*?)</(?:pubDate|published|updated|dc:date)>', block, re.DOTALL | re.IGNORECASE)

        if t_match and l_match:
            title = clean_html(t_match.group(1))
            link = clean_html(l_match.group(1))
            dt = parse_date(d_match.group(1) if d_match else "")
            if title and link.startswith('http'):
                items.append({
                    "title": title,
                    "link": link,
                    "source": source_name,
                    "category": category,
                    "type": "YouTube" if is_youtube else "記事",
                    "published": dt.strftime('%Y-%m-%d %H:%M'),
                    "timestamp": dt.timestamp()
                })
    return items

def main():
    if not os.path.exists('sources.json'):
        print("sources.json が見つかりません")
        return

    with open('sources.json', 'r', encoding='utf-8') as f:
        sources = json.load(f)

    all_news = []
    seen_links = set()

    for src in sources:
        name = src.get('name', '不明')
        url = src.get('url', '')
        category = src.get('category', 'その他')
        src_type = src.get('type', 'blog')

        # 除外ソースのスキップ
        if any(ex.lower() in name.lower() for ex in EXCLUDE_SOURCES):
            print(f"[除外] {name}")
            continue

        if not url:
            continue

        is_yt = ('youtube.com' in url or 'youtu.be' in url or src_type.lower() == 'youtube')
        print(f"取得中: [{category}] {name} -> {url}")

        try:
            content = fetch_url(url)
            fetched = parse_feed_items(content, name, category, is_youtube=is_yt)
            print(f"  -> {len(fetched)} 件取得成功")

            for item in fetched:
                if item['link'] in seen_links:
                    continue
                seen_links.add(item['link'])
                # 英語タイトルを日本語に翻訳
                item['title'] = translate_to_ja(item['title'])
                all_news.append(item)

            time.sleep(0.5)
        except Exception as e:
            print(f"  -> [取得エラー] {name}: {e}")

    # 新しい順にソート
    all_news.sort(key=lambda x: x['timestamp'], reverse=True)

    output = {
        "updated_at": datetime.now(JST).strftime('%Y-%m-%d %H:%M:%S JST'),
        "items": all_news
    }

    with open('news.json', 'w', encoding='utf-8') as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"完了！合計 {len(all_news)} 件を news.json に保存しました。")

if __name__ == '__main__':
    main()
