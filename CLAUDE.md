# Podcast Transcript Search (CSSE 417, Team 07 "Computa")

A public web app that searches podcast transcripts and jumps the audio player to **the moment** a topic comes up. Answers use retrieval-augmented generation (RAG): our code finds the most relevant transcript chunks and sends them to Gemini in one prompt. **It is not an agent:** each answer is one stateless model call, and our code (not the model) decides what to retrieve.

## Course documents

The assignment lives in the public [course documents repo](https://github.com/CSSE417-AI-Apps/documents). Read the relevant page before planning a phase:

- [Lab 1 instructions](https://github.com/CSSE417-AI-Apps/documents/blob/main/Labs/Lab_1_Search_Podcast_Transcripts.md). Still a draft: milestones, deliverables and grading are TODO. Don't guess at them; ask us or check the page again.
- Slides: [Phase 0](https://github.com/CSSE417-AI-Apps/documents/blob/main/Slides/P1_Podcast_Search/Phase_0_Chunking_and_Vector_Search.md), [Phase 1](https://github.com/CSSE417-AI-Apps/documents/blob/main/Slides/P1_Podcast_Search/Phase_1_Flask_App_and_Generative_Text.md), [Phase 2](https://github.com/CSSE417-AI-Apps/documents/blob/main/Slides/P1_Podcast_Search/Phase_2_Firebase_App_Using_GCP.md). Each ends with "Your team's assignment": that's the checklist for the phase.

When this file and the slides disagree, this file wins (it records our team's decisions), but point out the difference.

## Phases

| Phase | What | Folder |
|---|---|---|
| **0 (current)** | RSS → transcripts → chunks → ChromaDB → command-line search | `phase_0_command_line_search/` |
| 1 | Local Flask JSON API + static pages, Gemini summary and follow-up chat | `phase_1_local_flask_app/` |
| 2 | The same app on Firebase Hosting + Cloud Functions, Firestore vector search, Vertex AI | TBD |
| 3 | A scheduled pipeline keeps it current with new episodes | TBD |

ChromaDB is the vector database for Phases 0 and 1. Each phase folder stands alone: no shared module across phases, so some duplication is fine. Phase-specific notes go in a `CLAUDE.md` inside that phase's folder; read it before working on that phase.

## Podcasts

Our Lab 0 favorites, listed in `data/podcasts.json` (details on every show we looked at are in the `podcasts/` folder of our [Git Workflow repo](https://github.com/CSSE417-AI-Apps/W2627-Git-Workflow-Team-07)). Counts checked against the live feeds on 2026-12-08:

| Podcast (`folder_name`) | Episodes | Transcripts in the feed |
|---|---|---|
| Top Traders Unplugged (`top-traders-unplugged`) | 989 | 228 have **SRT** and word-level JSON; 362 HTML only (no timestamps); the rest none |
| Heart Rate Variability Podcast (`heart-rate-variability-podcast`) | 106 | 105 **VTT**. "This Week In HRV - Episode 26" has none |
| Chat With Traders (`chat-with-traders`) | 341 | None: audio only, so Whisper |

- **Top Traders Unplugged:** use only the 228 episodes with SRT unless we decide otherwise. Its SRT has no speaker names, uses commas in timestamps (`00:00:01,360`), and wraps one cue over several lines (join them with a space). Cues are short and often stop mid-sentence.
- **Heart Rate Variability:** one episode's audio is `audio/x-m4a`, not mp3. Take the file extension from `audio_type`, never assume `.mp3`.
- **Chat With Traders:** start with about 150 episodes (roughly 10 hours of Whisper), not all 341.
- Every episode in all three feeds has a unique `<guid>`.

## Folder and file names

- **Podcast folders** are the `folder_name` from `podcasts.json`. Its fields are `folder_name`, `title`, `feed_url`; there's no `enabled` field (to skip a podcast, use `--podcast` or remove it).
- **Episode files** are named `{episode}`: see the open question below. Never build a filename from an episode title. Titles contain `:` and `?`, which Windows doesn't allow in filenames, and titles get edited.

## Data layout (Phases 0–1)

```
data/
  podcasts.json                                hand-written: folder_name, title, feed_url  [committed]
  {folder_name}/feed.xml                       s1: the RSS feed as downloaded              [gitignored]
  {folder_name}/episodes.json                  s1: one dict per episode                    [committed]
  {folder_name}/raw_transcripts/{episode}.vtt|.srt  s2: the feed's captions, as published  [gitignored]
  {folder_name}/audio/{episode}.mp3|.m4a       s2: only when there are no captions         [gitignored]
  {folder_name}/transcripts/{episode}.json     s3: {episode, source, segments}             [committed]
  {folder_name}/chunks/{size}/{episode}.json   s4: one folder per chunk size               [gitignored]
  chromadb/                                    s5: one collection per size, chunks_{size}  [gitignored]
  logs/                                        long runs                                   [gitignored]
```

Episode fields in `episodes.json`: `guid`, `episode` (the file name), `title`, `date` (ISO 8601), `description` (plain text), `audio_url`, `audio_type`, `duration_seconds`, `transcript_url` and `transcript_type` (both `null` when there's none).

Rule of thumb: commit what's slow to make (transcripts: Whisper takes hours), ignore what's big (audio, ChromaDB) or quick to rebuild (feeds, captions, chunks).

## Pipeline conventions (Phase 0)

- One script per stage, `s1_discover.py` through `s6_search.py`, run from the repo root: `python -m phase_0_command_line_search.s6_search "..."`. Build paths from the repo root, never from the current folder.
- A stage reads the previous stage's folder and writes its own. It **skips finished work**, so a crash costs nothing. Support `--limit N`, `--force` and `--podcast FOLDER_NAME` where they make sense.
- **Exception: `s1_discover` always re-downloads the feeds and rewrites `episodes.json`.** It's cheap, and skipping would hide new episodes. An episode keeps its `{episode}` name across runs (matched by `guid`).
- Parse feeds with `xml.etree.ElementTree` and the Podcasting 2.0 namespace (`https://podcastindex.org/namespace/1.0`), not regex. An item can have several `<podcast:transcript>` tags (Top Traders Unplugged has SRT, JSON and HTML); choose by `type` (`application/srt`, `text/vtt`).
- Downloads stream to `{file}.part` and are renamed only when complete. A failed download warns, counts it and moves on.
- **One transcript shape** from every source: `{"start", "end", "speaker", "text"}` segments, `source` = `feed_vtt`, `feed_srt` or `whisper`. `speaker` is `null` when the source has none (SRT, Whisper). From s4 on, nothing knows which path an episode took.
- Every transcript starts with **header segments** at `start = end = 0`, speaker `Episode info`: `Podcast episode title: ...`, then `Podcast episode description: ...`. Later stages treat them as ordinary transcript.
- Keep timestamps through every stage. Chunks group **whole segments** (never split one), so a chunk's `start` and `end` are exact and a result links to `audio_url#t=SECONDS`.
- Chunk sizes are in **characters**: start with the slides' 500 (100 overlap) and 1000 (150 overlap). Chunk IDs are `{folder_name}/{episode}/{NNN}` and must come out identical on a rebuild, because s5 uses them to skip indexed episodes.
- ChromaDB with its built-in `all-MiniLM-L6-v2` embeddings and `cosine` space. Metadata values are strings, numbers or booleans only; copy the episode's title, date and `audio_url` onto every chunk.
- Show users **similarity** (`1 − distance`), never raw distance. s6 keeps the best chunk per episode by default (`--no-distinct` turns that off).
- Plain Python and the plain `chromadb` client. No LangChain. One `requirements.txt` at the repo root.
- Whisper: `faster-whisper` with `large-v3-turbo`, only for episodes with no captions. The slides' `device="mps"` is Apple-only; on our machines use `device="auto"` (NVIDIA GPU if set up, else CPU), and consider `small.en` on CPU.

## App conventions (Phase 1+)

- `public/` is plain HTML, CSS and JavaScript with no server templates; Flask only answers `/api/*` with JSON. That keeps Phase 2 a move, not a rewrite.
- Bind Flask to `127.0.0.1`, not `0.0.0.0`: anyone who can reach it can spend our Gemini quota.
- Gemini through Google AI Studio, key in `.env` as `GEMINI_API_KEY`, loaded with `python-dotenv`. Our Claude Pro plans don't cover API calls from our app. Free-tier prompts may be used by Google: nothing private goes in.
- Model names change often. Keep the model list in one line of config, and check `client.models.list()` before assuming a model exists.
- No AI on the search page. Put each model call behind a user action (opening an episode, asking a follow-up).
- Prompts live in `prompts/*.txt`, never in code, and are re-read on every request. Show the full prompt that was sent ("View full prompt" or a log).
- Model output is untrusted: render it by building DOM nodes, never `innerHTML`.
- Chat caps are enforced on the server (question length, history, follow-ups, output tokens). Never accept conversation history or context from the browser.

## Environment and secrets

- Teammates use different machines, including Windows. Give commands that work in PowerShell too (`python`, not `python3`; `.venv\Scripts\activate`). Personal setup notes go in your own `CLAUDE.local.md`, which is gitignored.
- Always pass `encoding="utf-8"` to `open()`, `read_text()` and `write_text()`. Windows defaults to cp1252, which garbles curly quotes in titles. Write JSON with `ensure_ascii=False, indent=2`.
- API keys and credentials go in a gitignored `.env`. This repo is public: no secrets, and no real names or emails (use GitHub usernames).

## Long-running and paid operations

Some jobs take hours (Whisper over many episodes, a full re-index) or cost money (Gemini calls in a loop, cloud deploys, anything that creates cloud resources).

- **Before running one, make sure we understand it.** Say what it will do, how long it should take, what it could cost and how to stop it. Then ask us once. If our answer suggests we don't understand, explain again before going ahead.
- Test on a small sample first (`--limit 3`), and report how long it took before suggesting the full run. Don't start multi-hour jobs yourself: give us the command, with output going to `data/logs/`.
- **Never run anything that spends money or creates cloud resources without asking first:** `firebase deploy`, `gcloud ... create`, enabling APIs, changing billing.
- Never propose services that bill by the hour whether used or not (Vertex AI Vector Search endpoints, VMs, Cloud SQL, functions with `min_instances > 0`). Use only scale-to-zero, pay-per-use services.
- Phase 2: budgets only send email. Build and dry-run the budget kill switch before anything that can spend money. Firestore rules deny all client access; never "test mode".

## Working with us

We're students building this to **learn**, so our understanding matters more than speed. Each of us needs to be able to explain every part of our code to the team and to Dr. Fisher.

- **Ask before design decisions:** architecture, data model, prompts, chunking, retrieval, evaluation. Offer two or three options with tradeoffs and a recommendation, and let us choose. Mechanics (boilerplate, config, renames, formatting) you can just do.
- **Explain why, not just what.** Point out the lines worth understanding. If we ask for something that's a bad idea, say so.
- **Build in small steps** we can read and run, not a whole feature from a one-line request.
- **Be honest.** Don't invent APIs or flags; check the installed version or the docs. Don't say something works unless you ran it.
- **Stay in scope.** Change only what the task needs. Don't rewrite teammates' code unless asked. Flag anything that affects them, especially changes to the data layout or file formats.
- After a change, say in a few lines what changed and how to test it.
- When search gets something wrong, help us add the question and what we expected to our list of misses. It becomes our evaluation set in Lab 3.

## Code style

- Every Python script has a `main()` function and ends with `if __name__ == "__main__": main()`. Helper functions get short docstrings.
- Use `pathlib` for paths and `argparse` for flags. For on/off flags use `argparse.BooleanOptionalAction`, never `type=bool` (`bool("false")` is `True`).

## Git rules (CSSE 417)

- `main` is protected. Every change goes on a **branch** and reaches `main` through a **pull request** approved by **at least two other teammates**. We're a team of 4, so the author doesn't need to wait for everyone. If someone is about to work on `main`, remind them to make a branch first.
- Never try to get around these rules: no force-pushing, no pushing to `main`, and never suggest turning off or editing the ruleset.
- Never run `git commit` or `git push`, and never create, approve or merge pull requests. The humans on this team do those in GitHub Desktop and on github.com.
- Read-only git commands (`status`, `diff`, `log`, `fetch`) are fine.
- You may resolve merge conflicts by editing the conflicted files. If you start a merge yourself, use `git merge --no-commit` so a human makes the merge commit.
- When asked to review a pull request, write the review comments in chat for a human to edit and post. Do not post them.

## Open questions for the team

- **Phase 0 folder name.** PR #5 uses `phase0/`; the slides and this file use `phase_0_command_line_search/`. Pick one before s2 lands.
- **How `{episode}` is made.** Recommendation: a 16-character hex hash of the RSS `guid` (`hashlib.blake2b(guid.encode("utf-8"), digest_size=8).hexdigest()`), like Team 01 Jarvis. It never changes, works on Windows, and every episode in our feeds has a unique guid. Never Python's built-in `hash()`, which changes every run.
- **Top Traders Unplugged: SRT or JSON?** Its 228 captioned episodes also publish word-level JSON (`startTime`, `endTime`, `body` per word). SRT is simpler to parse; JSON lets us cut segments at sentence ends.
- **Chat With Traders:** which ~150 episodes (newest, or spread across years)?
- Phase 2 and 3 folder names.
