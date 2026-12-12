import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import feedparser
from bs4 import BeautifulSoup
from deep_translator import GoogleTranslator

# 検索ワードの設定
NO_KEYWORDS = ["エロ", "アダルト", "ゴムテ", "集団ストーカー", "集団いじめ"]


def is_ng_content(title: str, summary: str, source_type: str) -> bool:
    if source_type == "rss":
        text = f"{title} {summary}"
    elif source_type == "youtube":
        text = f"{title} {summary}"
    else:
        return False

    for ke in NO_KEYWORDS:
        if ke in text:
            return True
    return False


def translate_text(text: str) -> str:
    if not text:
        return ""
    try:
        translated = GoogleTranslator(source='auto', target='ja').translate(text)
        return translated if translated else text
    except Exception:
        return text


def parse_rss_feed(source: dict[str, Any], tab: str, source_type: str) -> list[dict[str, Any]]:
    items = []
    try:
        data = feedparser.parse(source['url'])
    except Exception:
        return items

    for entry in data.entries:
        title = getattr(entry, 'title', "")
        summary = getattr(entry, 'description', getattr(entry, 'summary', ""))
        soup = BeautifulSoup(summary, "html.parser")
        clean_summary = soup.get_text() if title else summary

        if is_ng_content(title, clean_summary, source_type):
            continue

        link = getattr(entry, 'link', "")
        video_id = getattr(entry, 'yt_videoid', "")

        if not video_id:
            try:
                import urllib.request
                req = urllib.request.Request(
                    link, 
                    headers={'User-Agent': 'Mozilla/5.0'}
                )
                html = urllib.request.urlopen(req).read()
                soup_link = BeautifulSoup(html, "html.parser")
                video_id_meta = soup_link.find("meta", itemprop="videoId")
                if video_id_meta:
                    video_id = video_id_meta.get("content")
            except Exception:
                pass

        if not video_id:
            continue

        tab_id = source.get('tab_id', tab)
        title = title.strip()
        clean_summary = clean_summary.strip()

        original_title = title
        if is_translated := source.get('is_translated', False):
            title = translate_text(title)
            clean_summary = translate_text(clean_summary)

        author = getattr(entry, 'author', source.get('source_title', 'YouTube'))

        try:
            published_dt = datetime.fromisoformat(entry.published)
        except Exception:
            published_dt = datetime.now(timezone.utc)

        items.append({
            "id": f"yt_{video_id}",
            "tab": tab_id,
            "kind": "youtube",
            "original_title": original_title,
            "title": title,
            "summary": clean_summary,
            "url": link,
            "source": author,
            "published_at": published_dt.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "thumbnail": f"https://img.youtube.com/vi/{video_id}/hqdefault.jpg",
            "is_translated": is_translated
        })
    return items


def parse_youtube_feed(source: dict[str, Any], tab: str, source_type: str) -> list[dict[str, Any]]:
    return parse_rss_feed(source, tab, source_type)


def main():
    root_dir = Path(__file__).resolve().parent
    sources_path = root_dir / "sources.json"
    news_json_path = root_dir / "news.json"
    index_html_path = root_dir / "index.html"
    index_tpl_path = root_dir / "template.html"

    with open(sources_path, 'r', encoding='utf-8') as f:
        sources = json.load(f)

    all_items = []
    for source in sources:
        if source.get('type') == 'rss':
            feed_data = parse_rss_feed(source, tab=source.get('tab', 'RSS'), source_type='rss')
            if feed_data:
                all_items.extend(feed_data)
        elif source.get('type') == 'youtube':
            video_data = parse_youtube_feed(source, tab=source.get('tab', 'YouTube'), source_type='youtube')
            if video_data:
                all_items.extend(video_data)

    all_items = sorted(all_items, key=lambda x: x["published_at"], reverse=True)

    seen_ids = set()
    unique_items = []
    for item in all_items:
        if item["id"] not in seen_ids:
            seen_ids.add(item["id"])
            unique_items.append(item)

    news_json_path.parent.mkdir(parents=True, exist_ok=True)
    with open(news_json_path, 'w', encoding='utf-8') as f:
        json.dump(unique_items, f, ensure_ascii=False, indent=2)

    if index_tpl_path.exists():
        with open(index_tpl_path, 'r', encoding='utf-8') as f:
            html_tpl = f.read()
        html_content = html_tpl.replace("{{NEWS_DATA}}", json.dumps(unique_items, ensure_ascii=False))

        index_html_path.parent.mkdir(parents=True, exist_ok=True)
        with open(index_html_path, 'w', encoding='utf-8') as f:
            f.write(html_content)


if __name__ == "__main__":
    main()
