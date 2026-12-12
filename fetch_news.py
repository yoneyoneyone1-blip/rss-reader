import json
import time
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
import urllib.parse
import urllib.request

import feedparser
import requests
from bs4 import BeautifulSoup
from deep_translator import GoogleTranslator

# 共通して除外する明らかなスパム・成人向けワード
NG_KEYWORDS = ["エロ", "アダルト", "18禁", "無修正", "出会い系"]

def is_ng_content(title: str, summary: str, source_type: str) -> bool:
    """
    コンテンツを除外するかどうかを判定する
    source_type: 'youtube' または 'rss'
    """
    text = f"{title} {summary}"

    # 共通のNGワードチェック
    for kw in NG_KEYWORDS:
        if kw in text:
            return True

    # 1. YouTubeの登録チャンネル
    # YouTube側の規約を通過しているため、過度な制限はかけず上記NG以外は通す
    if source_type == "youtube":
        return False

    # 2. ブログ・まとめサイト（RSS）
    # 運営者が選別した記事を尊重し、宣伝アフィリエイトや広告枠系のみを弾く
    rss_ng_words = ["【PR】", "広告", "アフィリエイト", "無料登録", "今すぐクリック"]
    for kw in rss_ng_words:
        if kw in text:
            return True

    return False

def translate_text(text: str) -> str:
    if not text:
        return ""
    try:
        return GoogleTranslator(source='auto', target='ja').translate(text)
    except Exception:
        return text

def parse_rss_feed(url: str, tab_id: str, kind: str) -> list[dict[str, Any]]:
    parsed = feedparser.parse(url)
    items = []
    
    for entry in parsed.entries[:20]:
        title = entry.get("title", "")
        summary = entry.get("summary", "")
        # HTMLタグ除去
        summary_clean = BeautifulSoup(summary, "html.parser").get_text() if summary else title
        
        # フィルタリング適用 (RSS扱い)
        if is_ng_content(title, summary_clean, source_type="rss"):
            continue

        link = entry.get("link", "")
        
        # 翻訳が必要な場合の簡易処理
        original_title = title
        if any(ord(c) > 127 for c in title[:10]): # 日本語以外が混ざっている場合など
            title = translate_text(title)

        items.append({
            "id": f"{tab_id}-{abs(hash(link))}",
            "tab": tab_id,
            "kind": kind,
            "title": title,
            "original_title": original_title,
            "summary": summary_clean,
            "url": link,
            "source": parsed.feed.get("title", "WEB"),
            "published_at": entry.get("published", datetime.utcnow().isoformat()),
            "is_translated": True if title != original_title else False
        })
        
    return items

def parse_youtube_feed(channel_id: str, tab_id: str) -> list[dict[str, Any]]:
    # YouTubeはRSS形式、もしくはAPI等から取得する想定の汎用処理
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    parsed = feedparser.parse(url)
    items = []

    for entry in parsed.entries[:10]:
        title = entry.get("title", "")
        
        # フィルタリング適用 (YouTube扱い)
        if is_ng_content(title, "", source_type="youtube"):
            continue

        link = entry.get("link", "")
        video_id = entry.get("yt_videoid", "")
        thumbnail = f"https://img.youtube.com/vi/{video_id}/hqdefault.jpg" if video_id else ""

        items.append({
            "id": f"{tab_id}-yt-{video_id}",
            "tab": tab_id,
            "kind": "youtube",
            "title": title,
            "original_title": title,
            "summary": "",
            "url": link,
            "source": parsed.feed.get("title", "YouTube"),
            "published_at": entry.get("published", datetime.utcnow().isoformat()),
            "thumbnail": thumbnail,
            "is_translated": False
        })

    return items

def main():
    with open("sources.json", "r", encoding="utf-8") as f: 
     targets = json.load(f)targets = 【 ]
for tab in data.get('tabs', []):
for category in ['rss', 'blogs', 'youtube']:
 targets.extend(tab.get(category, [])
    # 運用に合わせてここのURLやIDを管理する構成
     targets = [
        # 例: {"type": "youtube", "id": "チャンネルID", "tab": "baseball"},
        # 例: {"type": "rss", "url": "ブログRSS", "tab": "baseball", "kind": "article"}
     ]

    all_items = []

    for target in targets:
        if target["type"] == "rss":
            items = parse_rss_feed(target["url"], target["tab"], target["kind"])
            all_items.extend(items)
        elif target["type"] == "youtube":
            items = parse_youtube_feed(target["id"], target["tab"])
            all_items.extend(items)

    # 重複削除などを適用して保存
    output_path = Path(__file__).resolve().parent.parent/"news.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(all_items, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
