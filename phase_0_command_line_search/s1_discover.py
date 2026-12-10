"""Step 1: download each podcast's RSS feed listed in data/podcasts.json.

Saves to data/<folder_name>/feed.xml. Always re-downloads, so new episodes show up.

Usage (from the repo root):
    python phase_0_command_line_search/s1_discover.py
"""

import json
import urllib.error
import urllib.request
from pathlib import Path

# Repo root is one level up from this file (phase_0_command_line_search/ -> repo root).
REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
PODCASTS_FILE = DATA_DIR / "podcasts.json"

# Some podcast hosts reject Python's default User-Agent ("Python-urllib/3.x").
USER_AGENT = "Team07-PodcastSearch/0.1 (CSSE 417 class project)"
TIMEOUT_SECONDS = 30


def load_podcasts(path):
    """Return the list of podcast dicts from podcasts.json."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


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
    # Write raw bytes: the XML declares its own encoding, so we don't decode it.
    out_path.write_bytes(feed_bytes)


def main():
    podcasts = load_podcasts(PODCASTS_FILE)
    failures = []

    for podcast in podcasts:
        name = podcast["folder_name"]
        try:
            save_feed(podcast)
            print(f"[downloaded] {name}")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            # URLError covers HTTPError (404, 500...) and DNS/connection problems.
            print(f"[FAILED] {name}: {e}")
            failures.append(name)

    print(f"\nDone: {len(podcasts) - len(failures)} ok, {len(failures)} failed.")
    if failures:
        print("Failed:", ", ".join(failures))


if __name__ == "__main__":
    main()
