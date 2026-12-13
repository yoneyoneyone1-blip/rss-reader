import email.utils
import html
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))


def fetch_url(url):
  req = urllib.request.Request(
      url,
      headers={
          "User-Agent": (
              "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
              " (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
          ),
          "Accept": (
              "application/rss+xml, application/xml, text/xml,"
              " application/atom+xml, text/html;q=0.9, */*;q=0.8"
          ),
          "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
      },
  )
  try:
    with urllib.request.urlopen(req, timeout=25) as res:
      raw = res.read()
      charset = res.headers.get_content_charset()
      if not charset:
        # XML宣言やmetaタグからエンコーディング推測
        head = raw[:500].decode("ascii", errors="ignore")
        m = re.search(r'encoding=["\']([^"\']+)["\']', head, re.IGNORECASE)
        charset = m.group(1) if m else "utf-8"
      try:
        return raw.decode(charset, errors="replace")
      except LookupError:
        return raw.decode("utf-8", errors="replace")
  except Exception as e:
    raise Exception(f"URL取得エラー: {e}")


def resolve_youtube_rss(url):
  if "feeds/videos.xml" in url:
    return url
  if "channel_id=" in url:
    cid = url.split("channel_id=")[1].split("&")[0]
    return f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
  if "/channel/" in url:
    cid = url.split("/channel/")[1].split("/")[0].split("?")[0]
    return f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"

  try:
    page_html = fetch_url(url)
    patterns = [
        r'"channelId":"(UC[\w-]+)"',
        r'itemprop="identifier" content="(UC[\w-]+)"',
        r'"externalId":"(UC[\w-]+)"',
        r"https://www\.youtube\.com/channel/(UC[\w-]+)",
    ]
    for pat in patterns:
      match = re.search(pat, page_html)
      if match:
        return f"https://www.youtube.com/feeds/videos.xml?channel_id={match.group(1)}"
  except Exception as e:
    print(f"YouTubeチャンネルIDの取得に失敗 ({url}): {e}")
  return url


def parse_date(date_str):
  if not date_str:
    return datetime.now(JST)
  date_str = date_str.strip()
  try:
    dt = datetime.fromisoformat(date_str.replace("Z", "+00:00"))
    if dt.tzinfo is None:
      dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(JST)
  except ValueError:
    pass
  try:
    dt = email.utils.parsedate_to_datetime(date_str)
    if dt.tzinfo is None:
      dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(JST)
  except Exception:
    return datetime.now(JST)


def local_name(tag):
  return tag.split("}", 1)[-1] if "}" in tag else tag


def clean_xml_string(xml_text):
  # BOMの除去
  xml_text = xml_text.lstrip("\ufeff")
  # XMLで使えない不正な制御文字を除去
  xml_text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", "", xml_text)
  # 未エスケープの & (アンパサンド) を &amp; に置換（パースエラーの最大原因を解消）
  xml_text = re.sub(
      r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)",
      "&amp;",
      xml_text,
  )
  # 先頭のゴミ文字を除去して <?xml または <rss / <feed から開始させる
  start_match = re.search(r"<(\?xml|rss|feed|rdf:RDF)", xml_text, re.IGNORECASE)
  if start_match:
    xml_text = xml_text[start_match.start() :]
  # XML宣言をUTF-8に統一
  xml_text = re.sub(
      r"<\?xml.*?\?>",
      '<?xml version="1.0" encoding="UTF-8"?>',
      xml_text,
      count=1,
  )
  return xml_text.strip()


def clean_text(text):
  if not text:
    return ""
  text = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", text, flags=re.DOTALL)
  text = re.sub(r"<[^>]+>", "", text)
  return html.unescape(text).strip()


def parse_feed(xml_text, source_name, category, is_youtube):
  items = []
  cleaned_xml = clean_xml_string(xml_text)

  try:
    root = ET.fromstring(cleaned_xml)
  except ET.ParseError:
    print(f"  -> XML構造崩れのためフォールバック解析を実行: {source_name}")
    try:
      return parse_feed_fallback(cleaned_xml, source_name, category, is_youtube)
    except Exception as e:
      print(f"  -> フォールバックも失敗: {source_name}, {e}")
      return items

  feed_type = "YouTube" if is_youtube else "ブログ・記事"

  for elem in root.iter():
    tag = local_name(elem.tag)
    if tag in ("item", "entry"):
      title = "無題"
      link = ""
      pub_date = ""

      for child in elem:
        ctag = local_name(child.tag)
        if ctag == "title" and child.text:
          title = clean_text(child.text)
        elif ctag == "link":
          href = child.attrib.get("href")
          rel = child.attrib.get("rel")
          if href:
            if rel in (None, "alternate") or not link:
              link = href.strip()
          elif child.text:
            link = child.text.strip()
        elif ctag in ("pubDate", "published", "updated", "date") and child.text:
          if not pub_date or ctag in ("pubDate", "published"):
            pub_date = child.text.strip()

      if link:
        dt = parse_date(pub_date)
        items.append({
            "title": title,
            "link": link,
            "source": source_name,
            "category": category if category else feed_type,
            "type": feed_type,
            "published": dt.strftime("%Y-%m-%d %H:%M"),
            "timestamp": int(dt.timestamp()),
        })

  return items


def parse_feed_fallback(xml_text, source_name, category, is_youtube):
  items = []
  feed_type = "YouTube" if is_youtube else "ブログ・記事"

  item_blocks = re.findall(
      r"<(?:item|entry)[\s>].*?</(?:item|entry)>",
      xml_text,
      re.DOTALL | re.IGNORECASE,
  )
  if not item_blocks:
    item_blocks = re.findall(
        r"<(?:item|entry)[\s>].*?(?=<item|</item|<entry|</entry|$)",
        xml_text,
        re.DOTALL | re.IGNORECASE,
    )

  for block in item_blocks:
    title_match = re.search(
        r"<title[^>]*>(.*?)</title>", block, re.DOTALL | re.IGNORECASE
    )
    title = clean_text(title_match.group(1)) if title_match else "無題"

    link = ""
    link_attr = re.search(
        r'<link\s+[^>]*href=["\']([^"\']+)["\']', block, re.IGNORECASE
    )
    if link_attr:
      link = link_attr.group(1).strip()
    else:
      link_match = re.search(
          r"<link[^>]*>(.*?)</link>", block, re.DOTALL | re.IGNORECASE
      )
      if link_match:
        link = clean_text(link_match.group(1))

    date_match = re.search(
        r"<(?:pubDate|published|updated|date)[^>]*>(.*?)</(?:pubDate|published|updated|date)>",
        block,
        re.DOTALL | re.IGNORECASE,
    )
    pub_date = clean_text(date_match.group(1)) if date_match else ""

    if link and link.startswith("http"):
      dt = parse_date(pub_date)
      items.append({
          "title": title,
          "link": link,
          "source": source_name,
          "category": category if category else feed_type,
          "type": feed_type,
          "published": dt.strftime("%Y-%m-%d %H:%M"),
          "timestamp": int(dt.timestamp()),
      })

  return items


def extract_sources(data, parent_key=""):
  sources = []
  if isinstance(data, list):
    for entry in data:
      if isinstance(entry, str) and entry.startswith("http"):
        sources.append({"name": entry, "url": entry, "category": parent_key})
      elif isinstance(entry, dict):
        url = (
            entry.get("url")
            or entry.get("rss")
            or entry.get("feed")
            or entry.get("xmlUrl")
            or entry.get("link")
        )
        name = (
            entry.get("name")
            or entry.get("title")
            or entry.get("label")
            or url
        )
        cat = entry.get("category") or entry.get("group") or parent_key
        if url and isinstance(url, str) and url.startswith("http"):
          sources.append({"name": name, "url": url, "category": cat})
        else:
          sources.extend(extract_sources(entry, cat))
  elif isinstance(data, dict):
    for key, val in data.items():
      if isinstance(val, str) and val.startswith("http"):
        sources.append({"name": key, "url": val, "category": parent_key})
      else:
        next_cat = (
            key
            if key.lower()
            not in ("sources", "feeds", "items", "list", "urls")
            else parent_key
        )
        sources.extend(extract_sources(val, next_cat))
  return sources


def main():
  if not os.path.exists("sources.json"):
    print("sources.json が見つかりません")
    return

  with open("sources.json", "r", encoding="utf-8") as f:
    raw_sources = json.load(f)

  sources = extract_sources(raw_sources)
  print(f"検出されたソース数: {len(sources)} 件")
  all_items = []

  for src in sources:
    url = src["url"]
    name = src["name"]
    cat = src["category"]
    is_yt = "youtube.com" in url or "youtu.be" in url

    if is_yt:
      url = resolve_youtube_rss(url)

    print(f"取得中: [{name}] ({cat or '未分類'}) -> {url}")
    try:
      xml_text = fetch_url(url)
      items = parse_feed(xml_text, name, cat, is_yt)
      print(f"  -> {len(items)} 件取得成功")
      all_items.extend(items[:20])
    except Exception as e:
      print(f"  -> 取得エラー ({name}): {e}")

  all_items.sort(key=lambda x: x["timestamp"], reverse=True)
  seen_links = set()
  unique_items = []
  for item in all_items:
    if item["link"] not in seen_links:
      seen_links.add(item["link"])
      unique_items.append(item)

  os.makedirs("data", exist_ok=True)
  output = {
      "updated_at": datetime.now(JST).strftime("%Y-%m-%d %H:%M:%S JST"),
      "items": unique_items[:200],
  }

  try:
    with open("data/news.json", "w", encoding="utf-8") as f:
      json.dump(output, f, ensure_ascii=False, indent=2)
    print(
        f"完了: 合計 {len(unique_items[:200])} 件を data/news.json に保存し"
        "ました。"
    )
  except Exception as e:
    print(f"書き込みエラー: {e}")


if __name__ == "__main__":
  main()
