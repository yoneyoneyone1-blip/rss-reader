import json
import re
import time
import urllib.request
import urllib.error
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

# ---------------------------------------------------------
# キーワードによる強制カテゴリ判定（最優先ルール）
# ---------------------------------------------------------
def classify_category(title: str, source_name: str, default_category: str) -> str:
    text = f"{title} {source_name}"

    # 1. 日向坂46（純粋な日向坂関連のみを通し、投資系の誤爆を防ぐ）
    hinata_keywords = [
        "日向坂", "ひなたざか", "おひさま", "日向坂ちゃんねる",
        "正源司", "藤嶌", "小坂菜緒", "金村美玖", "丹生", "河田", "松田好花",
        "佐々木久美", "佐々木美玲", "加藤史帆", "
