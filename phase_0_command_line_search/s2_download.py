"""Step 2: download each episode's transcript, or its audio if the feed has none.

For each podcast in data/podcasts.json, for each episode in data/<folder_name>/episodes.json:
  - transcripts/<filename>.json exists        -> done already, skip
  - raw transcript or audio already downloaded -> skip
  - the feed links a transcript (VTT or SRT)   -> raw_transcripts/<filename>.vtt (or .srt)
  - otherwise, only with --audio               -> audio/<filename>.mp3 (or .m4a, from audio_type)
Podcasts in WHISPER_PODCASTS always take the audio path: their feed transcripts are ignored.

Audio is big, and only a podcast's owner needs it (to run Whisper), so it is
downloaded only when you ask for it with --audio.

Usage (from the repo root):
    python phase_0_command_line_search/s2_download.py                              # transcripts, every podcast
    python phase_0_command_line_search/s2_download.py tech-wont-save-us            # one podcast
    python phase_0_command_line_search/s2_download.py chat-with-traders --audio    # your podcast's audio
    python phase_0_command_line_search/s2_download.py --limit 5                    # quick test
    python phase_0_command_line_search/s2_download.py --force                      # download again

See README.md in this folder for long runs.
"""

import argparse
import http.client
import json
import mimetypes
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

# Repo root is one level up from this file (phase_0_command_line_search/ -> repo root).
REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
PODCASTS_FILE = DATA_DIR / "podcasts.json"

# Some podcast hosts reject Python's default User-Agent ("Python-urllib/3.x").
USER_AGENT = "Team07-PodcastSearch/0.1 (CSSE 417 class project)"
TIMEOUT_SECONDS = 60
CHUNK_BYTES = 1024 * 1024  # stream downloads 1 MB at a time

# Which episodes we use (see CLAUDE.md, "Pipeline: where we differ from the slides").
# Ignore the feed's transcripts and run Whisper on the audio. TTU's SRT timestamps are wrong:
# checked against the audio, lines are often 20-30 s off, and 178 of 228 SRTs jump backwards.
WHISPER_PODCASTS = {"top-traders-unplugged"}
# Only episodes published in this date range (inclusive, "YYYY-MM-DD"). A fixed range, not
# "the newest N", so a new episode in the feed never pushes a transcribed one out.
# chat-with-traders: the newest 150 when we chose them, #189 (2020-02-28) to #338 (2026-12-09).
# top-traders-unplugged: 230 episodes, from when its feed started having transcripts (SI316).
DATE_RANGES = {"chat-with-traders": ("2020-02-28", "2026-12-09"),
               "top-traders-unplugged": ("2024-10-05", "2026-12-09")}

# audio_type -> file extension. Anything else falls back to mimetypes, then the URL.
AUDIO_EXTENSIONS = {
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/x-m4a": ".m4a",
    "audio/mp4": ".m4a",
    "audio/m4a": ".m4a",
}


def load_json(path):
    """Read a UTF-8 JSON file."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def parse_args(podcast_names):
    """Read the command line: an optional podcast name, --audio, --limit and --force."""
    parser = argparse.ArgumentParser(description="Download transcripts, or audio when there is none.")
    parser.add_argument("podcast", nargs="?", help="only this podcast (its folder_name)")
    parser.add_argument("--audio", action="store_true",
                        help="also download audio for episodes with no transcript (owners only)")
    parser.add_argument("--limit", type=int, help="download at most N episodes in total")
    parser.add_argument("--force", action="store_true", help="download again even if already there")
    args = parser.parse_args()
    if args.podcast and args.podcast not in podcast_names:
        print(f"Unknown podcast '{args.podcast}'. Valid names:")
        for name in podcast_names:
            print(f"  {name}")
        sys.exit(1)
    return args


def select_episodes(name, episodes):
    """Apply our team's per-podcast rules: which episodes this pipeline uses at all."""
    if name in DATE_RANGES:
        first, last = DATE_RANGES[name]
        episodes = [e for e in episodes if first <= (e.get("date") or "")[:10] <= last]
    return episodes


def audio_extension(episode):
    """Return the audio file extension (".mp3", ".m4a", ...) from audio_type or the URL."""
    audio_type = (episode.get("audio_type") or "").lower()
    if audio_type in AUDIO_EXTENSIONS:
        return AUDIO_EXTENSIONS[audio_type]
    guessed = mimetypes.guess_extension(audio_type) if audio_type else None
    if guessed:
        return guessed
    suffix = Path(episode["audio_url"].split("?")[0]).suffix.lower()
    return suffix or ".mp3"


def already_have(folder, episode):
    """Return a reason string if this episode needs no download, else None."""
    stem = episode["filename"]
    if (folder / "transcripts" / f"{stem}.json").exists():
        return "transcript done"
    if folder.name not in WHISPER_PODCASTS:
        for raw in (folder / "raw_transcripts").glob(f"{stem}.*"):
            if raw.suffix != ".part":
                return "raw transcript there"
    for audio in (folder / "audio").glob(f"{stem}.*"):
        if audio.suffix != ".part":
            return "audio there"
    return None


def plan_download(folder, episode):
    """Return (kind, url, destination path) for one episode, or None if it has no URL."""
    stem = episode["filename"]
    if episode.get("transcript_url") and folder.name not in WHISPER_PODCASTS:
        ext = "." + episode["transcript_type"]  # s1 always sets it with transcript_url
        return "transcript", episode["transcript_url"], folder / "raw_transcripts" / f"{stem}{ext}"
    if episode.get("audio_url"):
        return "audio", episode["audio_url"], folder / "audio" / f"{stem}{audio_extension(episode)}"
    return None


def download(url, out_path):
    """Stream url to out_path via a .part file. Returns bytes written. Raises on failure."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    part_path = out_path.with_name(out_path.name + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    written = 0
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response, open(part_path, "wb") as f:
            expected = response.headers.get("Content-Length")
            while chunk := response.read(CHUNK_BYTES):
                f.write(chunk)
                written += len(chunk)
            # If the server hangs up early, read() just returns b"" instead of raising,
            # so compare against the size the server promised.
            if expected is not None and written != int(expected):
                raise OSError(f"incomplete download: got {written} of {expected} bytes")
    except BaseException:
        # Covers network errors and Ctrl-C: never leave a half file behind.
        part_path.unlink(missing_ok=True)
        raise
    part_path.replace(out_path)  # rename only once it's complete
    return written


def interleave(queues, limit):
    """Take jobs round-robin from each podcast's queue, so --limit spreads over podcasts."""
    jobs = []
    queues = [list(q) for q in queues if q]
    while queues and (limit is None or len(jobs) < limit):
        for q in list(queues):
            if limit is not None and len(jobs) >= limit:
                break
            jobs.append(q.pop(0))
            if not q:
                queues.remove(q)
    return jobs


def print_summary(stats, seconds, total_bytes):
    """Print one row per podcast, then the run time and GB downloaded."""
    header = (f"{'Podcast':<34}{'Episodes':>9}{'Downloaded':>12}{'Skipped':>9}"
              f"{'Failed':>8}{'Need audio':>12}")
    print()
    print(header)
    print("-" * len(header))
    for name, s in stats.items():
        print(f"{name:<34}{s['episodes']:>9}{s['downloaded']:>12}{s['skipped']:>9}"
              f"{s['failed']:>8}{s['need_audio']:>12}")
    minutes, secs = divmod(int(seconds), 60)
    print()
    print(f"Run time: {minutes} min {secs} s")
    print(f"Downloaded: {total_bytes / 1e9:.2f} GB")
    if any(s["need_audio"] for s in stats.values()):
        print("Need audio: no transcript in the feed. If it's your podcast, rerun with")
        print("  python phase_0_command_line_search/s2_download.py <podcast> --audio")


def main():
    # Titles have characters like "·" that Windows' default console encoding can't print.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    podcasts = load_json(PODCASTS_FILE)
    names = [p["folder_name"] for p in podcasts]
    args = parse_args(names)
    if args.podcast:
        names = [args.podcast]

    # Pass 1: decide what to download for each podcast.
    stats = {}
    queues = []
    for name in names:
        folder = DATA_DIR / name
        episodes_path = folder / "episodes.json"
        if not episodes_path.exists():
            print(f"[{name}] no episodes.json: run s1_discover.py first")
            continue

        episodes = select_episodes(name, load_json(episodes_path))
        s = stats[name] = {"episodes": len(episodes), "downloaded": 0, "skipped": 0,
                           "failed": 0, "need_audio": 0}
        queue = []
        for episode in episodes:
            if not args.force and already_have(folder, episode):
                s["skipped"] += 1
                continue
            plan = plan_download(folder, episode)
            if plan is None:
                print(f"  [warning] {name}: no transcript_url or audio_url for '{episode['title']}'")
                s["failed"] += 1
                continue
            if plan[0] == "audio" and not args.audio:
                s["need_audio"] += 1  # only the podcast's owner downloads audio
                continue
            queue.append((name, episode, *plan))
        queues.append(queue)

    # Pass 2: download, one file at a time, with progress.
    jobs = interleave(queues, args.limit)
    start = time.monotonic()
    total_bytes = 0
    for i, (name, episode, kind, url, out_path) in enumerate(jobs, start=1):
        prefix = f"[{i}/{len(jobs)}] {name} {out_path.name}"
        try:
            size = download(url, out_path)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError,
                http.client.HTTPException) as e:
            # URLError covers HTTPError (404, 500...); ValueError covers a malformed URL;
            # HTTPException covers IncompleteRead (a chunked response cut off partway).
            print(f"{prefix} FAILED: {e}")
            stats[name]["failed"] += 1
            continue
        total_bytes += size
        stats[name]["downloaded"] += 1
        print(f"{prefix} {kind} {size / 1e6:.1f} MB  {episode['title'][:60]}")

    print_summary(stats, time.monotonic() - start, total_bytes)


if __name__ == "__main__":
    main()
