"""Step 1: discover each podcast's episodes from its RSS feed.

For each podcast in data/podcasts.json:
  fetch_feeds()  saves the feed as data/<folder_name>/feed.xml (always re-downloads,
                 so new episodes show up)
  parse_feeds()  reads each saved feed.xml and writes show.json and episodes.json

Usage (from the repo root):
    python phase_0_command_line_search/s1_discover.py

To re-parse without the network, comment out fetch_feeds() in main().
"""

import hashlib
import html
import json
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

# Repo root is one level up from this file (phase_0_command_line_search/ -> repo root).
REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
PODCASTS_FILE = DATA_DIR / "podcasts.json"

# Some podcast hosts reject Python's default User-Agent ("Python-urllib/3.x").
USER_AGENT = "Team07-PodcastSearch/0.1 (CSSE 417 class project)"
TIMEOUT_SECONDS = 30

ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
PODCAST = "{https://podcastindex.org/namespace/1.0}"

# <podcast:transcript type="..."> values we can use, best first.
TRANSCRIPT_TYPES = [
    ("vtt", {"text/vtt"}),
    ("srt", {"application/srt", "application/x-subrip", "text/srt"}),
]


def load_podcasts(path):
    """Return the list of podcast dicts from podcasts.json."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------- fetch ----------


def download_feed(url):
    """Fetch a feed URL and return its raw bytes. Raises on HTTP/network errors."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return response.read()


def save_feed(podcast):
    """Download one podcast's feed to data/<folder_name>/feed.xml.

    Raises if the download fails.
    """
    out_path = DATA_DIR / podcast["folder_name"] / "feed.xml"
    feed_bytes = download_feed(podcast["feed_url"])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # Write raw bytes (the XML declares its own encoding) to feed.xml.part, then
    # rename, so a crash mid-write never leaves a half-written feed.xml.
    part_path = out_path.with_name("feed.xml.part")
    part_path.write_bytes(feed_bytes)
    part_path.replace(out_path)


def fetch_feeds(podcasts):
    """Download every podcast's feed. A failed feed prints FAILED and the loop moves on."""
    for podcast in podcasts:
        name = podcast["folder_name"]
        try:
            save_feed(podcast)
            print(f"[downloaded] {name}")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            # URLError covers HTTPError (404, 500...) and DNS/connection problems.
            print(f"[FAILED] {name}: {e}")


# ---------- parse ----------


def clean_text(text):
    """Turn an HTML snippet into plain text: drop tags, decode entities, squeeze spaces."""
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def episode_filename(guid):
    """Return the file name stem for an episode: a 16-character hash of its guid."""
    return hashlib.blake2b(guid.encode("utf-8"), digest_size=8).hexdigest()


def to_iso_date(pub_date):
    """Convert an RSS pubDate (RFC 2822) to ISO 8601, or None if it can't be read."""
    try:
        date = parsedate_to_datetime(pub_date)
    except (TypeError, ValueError):
        return None
    if date.tzinfo is None:  # "-0000" means UTC with no stated offset
        date = date.replace(tzinfo=timezone.utc)
    return date.isoformat()


def to_seconds(duration):
    """Convert an itunes:duration ("3665", "61:05" or "1:01:05") to seconds, or None."""
    if not duration:
        return None
    try:
        seconds = 0
        for part in duration.strip().split(":"):
            seconds = seconds * 60 + int(float(part))
        return seconds
    except ValueError:
        return None


def find_transcript(item):
    """Return (transcript_url, transcript_type) for the best transcript, or (None, None)."""
    links = {t.get("type"): t.get("url") for t in item.findall(f"{PODCAST}transcript")}
    for kind, mime_types in TRANSCRIPT_TYPES:
        for mime in mime_types:
            if links.get(mime):
                return links[mime], kind
    return None, None


def parse_show(channel):
    """Return show.json's dict from the feed's <channel>."""
    image = channel.find(f"{ITUNES}image")
    image_url = image.get("href") if image is not None else channel.findtext("image/url")
    return {
        "title": clean_text(channel.findtext("title")),
        "author": clean_text(channel.findtext(f"{ITUNES}author")),
        "link": (channel.findtext("link") or "").strip(),
        "image": image_url,
        "description": clean_text(channel.findtext("description")),
    }


def parse_episodes(channel, name):
    """Return episodes.json's list: one dict per <item>, skipping missing or duplicate guids."""
    episodes = []
    seen = set()
    for item in channel.findall("item"):
        title = clean_text(item.findtext("title"))
        guid = (item.findtext("guid") or "").strip()
        if not guid or guid in seen:
            problem = "duplicate" if guid else "missing"
            print(f"  [warning] {name}: skipped '{title}' ({problem} guid)")
            continue
        seen.add(guid)

        enclosure = item.find("enclosure")
        transcript_url, transcript_type = find_transcript(item)
        episodes.append({
            "guid": guid,
            "filename": episode_filename(guid),
            "title": title,
            "date": to_iso_date(item.findtext("pubDate")),
            "description": clean_text(item.findtext("description")),
            "audio_url": enclosure.get("url") if enclosure is not None else None,
            "audio_type": enclosure.get("type") if enclosure is not None else None,
            "duration_seconds": to_seconds(item.findtext(f"{ITUNES}duration")),
            "transcript_url": transcript_url,
            "transcript_type": transcript_type,
        })
    return episodes


def write_json(data, path):
    """Write data to path as readable UTF-8 JSON."""
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def parse_feeds(podcasts):
    """Rewrite show.json and episodes.json for every podcast that has a saved feed.xml."""
    for podcast in podcasts:
        name = podcast["folder_name"]
        folder = DATA_DIR / name
        feed_path = folder / "feed.xml"
        if not feed_path.exists():
            print(f"[no feed.xml] {name}")
            continue

        channel = ET.parse(feed_path).getroot().find("channel")
        write_json(parse_show(channel), folder / "show.json")
        episodes = parse_episodes(channel, name)
        write_json(episodes, folder / "episodes.json")

        with_transcript = sum(1 for e in episodes if e["transcript_type"])
        print(f"[parsed] {name}: {len(episodes)} episodes, {with_transcript} with a transcript")


def main():
    podcasts = load_podcasts(PODCASTS_FILE)
    fetch_feeds(podcasts)
    parse_feeds(podcasts)


if __name__ == "__main__":
    main()
