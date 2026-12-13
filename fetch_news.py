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
    with urllib.request.urlopen(req, timeout=2
