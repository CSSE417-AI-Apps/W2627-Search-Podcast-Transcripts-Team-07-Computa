"""Step 3: turn each downloaded transcript or audio file into transcripts/<filename>.json.

For each podcast in data/podcasts.json, for each episode s2 would download:
  - transcripts/<filename>.json exists     -> done already, skip
  - raw_transcripts/<filename>.vtt         -> convert (seconds)
  - raw_transcripts/<filename>.srt         -> convert (seconds)
  - audio/<filename>.*                     -> Whisper (minutes)
  - nothing downloaded                     -> counted as "not downloaded" (run s2 first)

Every transcript has the same shape, whichever path it took:
    {"filename": ..., "source": "feed_vtt" | "feed_srt" | "faster-whisper <model>",
     "segments": [{"start": 0, "end": 0, "speaker": "Episode info", "text": "Podcast episode title: ..."},
                  {"start": 12.3, "end": 15.8, "speaker": "SPEAKER_00", "text": "..."}, ...]}

Usage (from the repo root):
    python phase_0_command_line_search/s3_transcribe.py                      # every podcast
    python phase_0_command_line_search/s3_transcribe.py tech-wont-save-us    # one podcast
    python phase_0_command_line_search/s3_transcribe.py --limit 5            # quick test
    python phase_0_command_line_search/s3_transcribe.py --force              # redo existing transcripts
    python phase_0_command_line_search/s3_transcribe.py chat-with-traders --limit 1 --model tiny.en   # quick Whisper test

Whisper runs only on episodes whose audio you downloaded (s2 --audio), so a teammate without
audio only converts. It uses large-v3-turbo on an NVIDIA GPU and small.en on a CPU (--model to change).

Ctrl-C finishes the current episode, then stops. Rerun to continue.
"""

import argparse
import ctypes
import html
import json
import os
import re
import signal
import sys
import time
from pathlib import Path

# s2 decides which episodes we use (fixed date ranges for CWT and TTU) and which go through Whisper
# even with a feed transcript (TTU); s3 uses the same rules.
from s2_download import WHISPER_PODCASTS, select_episodes

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
PODCASTS_FILE = DATA_DIR / "podcasts.json"

MAX_CHARS = 300  # longest segment text, as in the slides
HEADER_SPEAKER = "Episode info"

# "00:01:02.345 --> 00:01:05.000" (VTT) or "00:01:02,345 --> 00:01:05,000" (SRT); hours optional.
TIME_LINE = re.compile(r"((?:\d+:)?\d{1,2}:\d{2}[.,]\d{1,3})\s*-->\s*((?:\d+:)?\d{1,2}:\d{2}[.,]\d{1,3})")
VOICE_TAG = re.compile(r"<v(?:\.[^ >]*)?\s+([^>]+)>")  # <v SPEAKER_00> or <v.loud Bob>
ANY_TAG = re.compile(r"<[^>]+>")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
# How ctranslate2 reports a missing NVIDIA library, e.g. "Library cublas64_12.dll is not found or cannot be loaded".
MISSING_GPU_LIBRARY = re.compile(r"(cublas|cudnn).*(not found|cannot be loaded)", re.IGNORECASE)

# Whisper model and number type for each device (see CLAUDE.md and the slides' notes):
# on an NVIDIA GPU the big accurate model; on a CPU a smaller English-only one that's fast enough.
WHISPER_SETTINGS = {
    "cuda": ("large-v3-turbo", "float16"),
    "cpu": ("small.en", "int8"),
}

stop_requested = False
whisper_model = None  # loaded the first time an episode needs Whisper
whisper_label = None
whisper_device = None


def request_stop(signum, frame):
    """Ctrl-C handler: finish the current episode, then stop."""
    global stop_requested
    if stop_requested:
        raise KeyboardInterrupt  # second Ctrl-C: stop now
    stop_requested = True
    print("\n[Ctrl-C] finishing this episode, then stopping. Press Ctrl-C again to stop now.")


def load_json(path):
    """Read a UTF-8 JSON file."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(data, path):
    """Write JSON via a .part file, renamed when complete, so a crash never leaves half a transcript."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part_path = path.with_name(path.name + ".part")
    with open(part_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write("\n")
    part_path.replace(path)


def to_seconds(stamp):
    """Convert "01:02:03.456", "02:03,456" or "02:03.456" to seconds."""
    seconds = 0.0
    for part in stamp.replace(",", ".").split(":"):
        seconds = seconds * 60 + float(part)
    return seconds


def parse_cues(text):
    """Parse VTT or SRT text into a list of {"start", "end", "speaker", "text"} cues.

    Works for both formats: each cue is a block with a "start --> end" line, then text lines.
    Cue numbers, the WEBVTT header and NOTE blocks have no time line, so they are skipped.
    """
    cues = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        lines = block.strip().split("\n")
        for i, line in enumerate(lines):
            match = TIME_LINE.search(line)
            if match:
                break
        else:
            continue  # no time line: header, NOTE or STYLE block
        raw = " ".join(lines[i + 1:])
        voice = VOICE_TAG.search(raw)
        # VTT writes & < > as &amp; &lt; &gt;, so decode them after removing the tags.
        cue_text = re.sub(r"\s+", " ", html.unescape(ANY_TAG.sub("", raw))).strip()
        if cue_text:
            cues.append({
                "start": to_seconds(match.group(1)),
                "end": to_seconds(match.group(2)),
                "speaker": html.unescape(voice.group(1).strip()) if voice else None,
                "text": cue_text,
            })
    return cues


def pack_pieces(text, max_chars=MAX_CHARS):
    """Split text into pieces of at most max_chars, at sentence ends where possible, else at spaces."""
    pieces, current = [], ""
    for sentence in SENTENCE_END.split(text):
        while len(sentence) > max_chars:  # one very long sentence: cut at the last space that fits
            cut = sentence.rfind(" ", 0, max_chars + 1)
            cut = cut if cut > 0 else max_chars
            if current:
                pieces.append(current)
                current = ""
            pieces.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if current and len(current) + 1 + len(sentence) > max_chars:
            pieces.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        pieces.append(current)
    return [p for p in pieces if p]


def split_long(segment):
    """Split a segment longer than MAX_CHARS into pieces.

    The feed only times the whole cue, so each piece's time is estimated from where its text
    sits in the cue: a piece halfway through the text starts about halfway through the cue.
    """
    if len(segment["text"]) <= MAX_CHARS:
        return [segment]
    pieces = pack_pieces(segment["text"])
    total = sum(len(p) for p in pieces)
    duration = segment["end"] - segment["start"]
    out, done = [], 0
    for piece in pieces:
        start = segment["start"] + duration * done / total
        done += len(piece)
        end = segment["start"] + duration * done / total
        out.append({"start": start, "end": end, "speaker": segment["speaker"], "text": piece})
    return out


def join_fragments(cues):
    """Join short cues (like TTU's SRT, broken mid-sentence) into sentences of at most MAX_CHARS.

    A sentence keeps its first cue's start and its last cue's end, so its time stays exact.
    """
    joined, current = [], None
    for cue in cues:
        if current and (len(current["text"]) + 1 + len(cue["text"]) > MAX_CHARS
                        or cue["speaker"] != current["speaker"]):
            joined.append(current)
            current = None
        if current is None:
            current = dict(cue)
        else:
            current["text"] += " " + cue["text"]
            current["end"] = cue["end"]
        if re.search(r"[.!?][\"')\]]*$", current["text"]):  # the sentence ended in this cue
            joined.append(current)
            current = None
    if current:
        joined.append(current)
    return joined


def convert_vtt(path):
    """Read a feed VTT: one segment per cue, long cues split into estimated-time pieces."""
    cues = parse_cues(path.read_text(encoding="utf-8"))
    return [piece for cue in cues for piece in split_long(cue)]


def convert_srt(path):
    """Read a feed SRT: join its fragments into sentences, then split any that are still too long."""
    cues = parse_cues(path.read_text(encoding="utf-8-sig"))
    return [piece for seg in join_fragments(cues) for piece in split_long(seg)]


# The NVIDIA math library Whisper needs on a GPU, under its Windows and Linux names.
CUBLAS_LIBRARY = "cublas64_12.dll" if os.name == "nt" else "libcublas.so.12"


def gpu_libraries_load():
    """Return True if NVIDIA's cuBLAS library can be loaded.

    A GPU can be found while cuBLAS isn't installed (common on Windows laptops). Checking first
    avoids downloading the 1.6 GB GPU model only to fall back to the CPU. ctypes looks for the
    library by name the same way ctranslate2 does, after ctranslate2 is imported.
    """
    try:
        ctypes.CDLL(CUBLAS_LIBRARY)
        return True
    except OSError:
        return False


def load_whisper(model_override, device=None):
    """Load the Whisper model once: on the GPU if there is one, else on the CPU.

    Imported here, not at the top, so converting VTT/SRT works without faster-whisper installed.
    """
    global whisper_model, whisper_label, whisper_device
    if whisper_model is not None:
        return
    import ctranslate2
    from faster_whisper import WhisperModel

    if device is None:
        device = "cpu"
        if ctranslate2.get_cuda_device_count() > 0:
            if gpu_libraries_load():
                device = "cuda"
            else:
                print(f"Found an NVIDIA GPU, but its {CUBLAS_LIBRARY} library isn't installed: using the CPU. "
                      "(--device cuda to try the GPU anyway.)")
    model_name, compute_type = WHISPER_SETTINGS[device]
    model_name = model_override or model_name
    print(f"Loading Whisper {model_name} on {device} ({compute_type}). The first time downloads the model.")
    whisper_model = WhisperModel(model_name, device=device, compute_type=compute_type)
    whisper_label = f"faster-whisper {model_name}"
    whisper_device = device


def run_whisper(path):
    """Transcribe one audio file with the loaded model and the slides' settings.

    Returns (segments, audio length in seconds).
    """
    segments, info = whisper_model.transcribe(
        str(path),
        language="en",                     # skip language detection
        vad_filter=True,                   # skip silence and music: fewer made-up lines
        beam_size=5,                       # try 5 candidate texts at each step, keep the best
        condition_on_previous_text=False,  # avoid the same line repeated forever
    )
    # transcribe() returns a generator: the real work happens in this loop, segment by segment.
    spoken = [{"start": s.start, "end": s.end, "speaker": None, "text": s.text.strip()}
              for s in segments if s.text.strip()]
    return spoken, info.duration


def transcribe_audio(path, model_override, device_override=None):
    """Run Whisper on one audio file. Returns (segments, audio seconds, seconds spent transcribing).

    Falls back to the CPU if the GPU's CUDA libraries are missing.
    """
    global whisper_model
    load_whisper(model_override, device_override)
    started = time.monotonic()  # after loading, so model download time isn't counted
    try:
        segments, duration = run_whisper(path)
    except RuntimeError as e:
        # A GPU can be found while NVIDIA's libraries (cuBLAS, cuDNN) aren't installed;
        # that only shows up here, on the first real use. Then switch to the CPU for the rest of the run.
        # Only for a missing library: any other GPU error (like out of memory) fails just this episode,
        # so a long run never quietly switches to a slower device and a different model.
        if whisper_device != "cuda" or not MISSING_GPU_LIBRARY.search(str(e)):
            raise
        print(f"  GPU unavailable ({e}). Switching to the CPU, which is much slower.")
        whisper_model = None
        load_whisper(model_override, device="cpu")
        started = time.monotonic()
        segments, duration = run_whisper(path)
    return segments, duration, time.monotonic() - started


def header_segments(episode):
    """The episode's title and description as segments at 0:00, "read out" by "Episode info"."""
    lines = []
    for label, value in (("title", episode.get("title")), ("description", episode.get("description"))):
        if value:
            lines += pack_pieces(f"Podcast episode {label}: {value}")
    return [{"start": 0, "end": 0, "speaker": HEADER_SPEAKER, "text": line} for line in lines]


def tidy(segments):
    """Round times to 2 decimals and drop empty text, as the slides do."""
    return [{"start": round(s["start"], 2), "end": round(s["end"], 2),
             "speaker": s["speaker"], "text": s["text"].strip()}
            for s in segments if s["text"].strip()]


def find_source(folder, stem):
    """Return (kind, path) for the downloaded file to transcribe, or (None, None)."""
    for kind in ("vtt", "srt"):
        path = folder / "raw_transcripts" / f"{stem}.{kind}"
        if path.exists() and folder.name not in WHISPER_PODCASTS:
            return kind, path
    for path in sorted((folder / "audio").glob(f"{stem}.*")):
        if path.suffix != ".part":
            return "audio", path
    return None, None


def parse_args(podcast_names):
    """Read the command line: an optional podcast name, --limit and --force."""
    parser = argparse.ArgumentParser(description="Make transcripts/<filename>.json from downloaded files.")
    parser.add_argument("podcast", nargs="?", help="only this podcast (its folder_name)")
    parser.add_argument("--limit", type=int, help="transcribe at most N episodes in total")
    parser.add_argument("--force", action="store_true", help="redo transcripts that already exist")
    parser.add_argument("--model", help="Whisper model to use instead of the default for this device "
                                        "(large-v3-turbo on a GPU, small.en on a CPU), e.g. tiny.en")
    parser.add_argument("--device", choices=["cuda", "cpu"],
                        help="run Whisper on this device instead of choosing automatically")
    args = parser.parse_args()
    if args.podcast and args.podcast not in podcast_names:
        print(f"Unknown podcast '{args.podcast}'. Valid names:")
        for name in podcast_names:
            print(f"  {name}")
        sys.exit(1)
    return args


def print_summary(stats, seconds):
    """Print one row per podcast, then the run time."""
    columns = ["episodes", "converted", "whisper", "skipped", "not_downloaded", "failed"]
    titles = ["Episodes", "Converted", "Whisper", "Skipped", "Not downloaded", "Failed"]
    header = f"{'Podcast':<34}" + "".join(f"{t:>{len(t) + 2}}" for t in titles)
    print()
    print(header)
    print("-" * len(header))
    for name, s in stats.items():
        print(f"{name:<34}" + "".join(f"{s[c]:>{len(t) + 2}}" for c, t in zip(columns, titles)))
    minutes, secs = divmod(int(seconds), 60)
    print()
    print(f"Run time: {minutes} min {secs} s")


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    signal.signal(signal.SIGINT, request_stop)

    podcasts = load_json(PODCASTS_FILE)
    names = [p["folder_name"] for p in podcasts]
    args = parse_args(names)
    if args.podcast:
        names = [args.podcast]

    # Pass 1: find the episodes that have something to transcribe.
    stats, jobs = {}, []
    for name in names:
        folder = DATA_DIR / name
        episodes_path = folder / "episodes.json"
        if not episodes_path.exists():
            print(f"[{name}] no episodes.json: run s1_discover.py first")
            continue
        episodes = select_episodes(name, load_json(episodes_path))
        s = stats[name] = dict.fromkeys(
            ["episodes", "converted", "whisper", "skipped", "not_downloaded", "failed"], 0)
        s["episodes"] = len(episodes)
        for episode in episodes:
            out_path = folder / "transcripts" / f"{episode['filename']}.json"
            if out_path.exists() and not args.force:
                s["skipped"] += 1
                continue
            kind, source = find_source(folder, episode["filename"])
            if kind is None:
                s["not_downloaded"] += 1
                continue
            jobs.append((name, episode, kind, source, out_path))
    if args.limit is not None:
        jobs = jobs[: args.limit]

    # Pass 2: transcribe, one episode at a time.
    start = time.monotonic()
    for i, (name, episode, kind, source, out_path) in enumerate(jobs, start=1):
        if stop_requested:
            print("Stopped. Rerun the same command to continue.")
            break
        prefix = f"[{i}/{len(jobs)}] {name} {out_path.name}"
        try:
            if kind == "vtt":
                segments, label = convert_vtt(source), "feed_vtt"
            elif kind == "srt":
                segments, label = convert_srt(source), "feed_srt"
            else:
                print(f"{prefix} running Whisper on {source.name}...")
                segments, duration, seconds = transcribe_audio(source, args.model, args.device)
                label = whisper_label
                label_note = f" ({duration / max(seconds, 0.01):.0f}x realtime)"
        except ImportError:
            print(f"{prefix} FAILED: faster-whisper isn't installed. Run: pip install -r requirements.txt")
            stats[name]["failed"] += 1
            continue
        except (OSError, ValueError, UnicodeDecodeError) as e:
            print(f"{prefix} FAILED: {e}")
            stats[name]["failed"] += 1
            continue
        except Exception as e:
            # Whisper and its audio decoder (PyAV) raise many kinds of errors, and one bad audio file
            # must not end an overnight run. Ctrl-C is a KeyboardInterrupt, not an Exception, so it still stops.
            print(f"{prefix} FAILED: {type(e).__name__}: {e}")
            stats[name]["failed"] += 1
            continue
        if not segments:
            problem = "Whisper heard no speech" if kind == "audio" else f"no cues found in {source.name}"
            print(f"{prefix} FAILED: {problem}")
            stats[name]["failed"] += 1
            continue
        transcript = {"filename": episode["filename"], "source": label,
                      "segments": tidy(header_segments(episode) + segments)}
        write_json(transcript, out_path)
        stats[name]["whisper" if kind == "audio" else "converted"] += 1
        note = label_note if kind == "audio" else ""
        print(f"{prefix} {label} {len(segments)} segments{note}  {episode['title'][:60]}")

    print_summary(stats, time.monotonic() - start)


if __name__ == "__main__":
    main()
