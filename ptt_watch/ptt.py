from typing import Dict, List, Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from .config import PTT_URL


BASE_URL = "https://www.ptt.cc"


#抓取PTT資料
def fetch_posts(fetch_pages: int = 1,exclude_pinned: bool = True) -> List[Dict[str, str]]:
    fetch_pages = max(1, int(fetch_pages)) 
    cookies = {"over18": "1"}
    headers = {"User-Agent": "Mozilla/5.0"}
    posts = []
    seen_ids = set()
    next_url: Optional[str] = PTT_URL
    for _ in range(fetch_pages):
        if not next_url:
            break

        resp = requests.get(next_url, cookies=cookies, headers=headers, timeout=20)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

        for post in parse_posts(soup, exclude_pinned=exclude_pinned):
            posts.append(post)
        next_url = find_previous_page_url(soup)
    return posts


def parse_posts(soup: BeautifulSoup, exclude_pinned: bool = True) -> List[Dict[str, str]]:
    posts = []
    for entry in soup.select(".r-ent"):
        title_tag = entry.select_one(".title")
        link_tag = title_tag.select_one("a") if title_tag else None
        if not title_tag or not link_tag:
            continue

        title = title_tag.get_text(strip=True)
        if exclude_pinned and "公告" in title:
            continue

        title_tag = entry.select_one(".title")
        link_tag = title_tag.select_one("a") if title_tag else None
        if not title_tag or not link_tag:
            continue

        title = title_tag.get_text(strip=True)
        href = link_tag.get("href", "")
        post_id = href.split("/")[-1].replace(".html", "")
        full_url = urljoin(BASE_URL, href)
        posts.append({"id": post_id, "title": title, "url": full_url})
    return posts


def find_previous_page_url(soup: BeautifulSoup) -> Optional[str]:
    for link in soup.select(".btn-group-paging a"):
        if link.get_text(strip=True) == "‹ 上頁":
            href = link.get("href", "")
            if href:
                return urljoin(BASE_URL, href)
    return None


#比對
def keyword_pattern_match(text: str, pattern: str) -> bool:
    """Match a keyword pattern. Asterisks match any substring."""
    if "*" not in pattern:      #沒有*的處理直接比對
        return pattern in text

    segments = pattern.split("*")   
    if all(seg == "" for seg in segments):
        return True

    pos = 0
    for seg in segments:                #依照星號往後找
        if seg == "":
            continue
        idx = text.find(seg, pos)       #從pos第幾個位置開始往後找
        if idx == -1:
            return False
        pos = idx + len(seg)            #供下一次find找位置 
    return True


def keyword_match(title: str, keywords: List[str]) -> bool:
    title_lower = title.lower()
    for keyword in keywords:
        if keyword_pattern_match(title_lower, keyword.lower()):
            return True
    return False

