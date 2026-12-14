# Podcast Transcript Search (CSSE 417, Team 07 "Computa")

A public web app that searches podcast transcripts and jumps the audio player to **the moment** a topic comes up. Answers use retrieval-augmented generation (RAG): our code finds the most relevant transcript chunks and sends them to Gemini in one prompt. **It is not an agent:** each answer is one stateless model call, and our code decides what to retrieve.

## Source material

- [Lab 1 instructions](https://github.com/CSSE417-AI-Apps/documents/blob/main/Labs/Lab_1_Search_Podcast_Transcripts.md) (still a draft: don't guess at missing milestones or grading; ask us).
- [Phase 0 slides](https://github.com/CSSE417-AI-Apps/documents/blob/main/Slides/P1_Podcast_Search/Phase_0_Chunking_and_Vector_Search.md): the stage-by-stage design for s1–s6. **Follow them.** This file only records what's different for our team.

## Phases

Phase 0 is RSS → transcripts → chunks → ChromaDB → command-line search. Phase 1 adds a local Flask app with Gemini; Phase 2 moves it to Firebase and Google Cloud. Each phase folder stands alone, and phase-specific notes go in a `CLAUDE.md` inside that folder.

## Podcasts

`data/podcasts.json` lists them, with fields `folder_name`, `title`, `feed_url` (no `enabled`: to skip a podcast, remove it). Counts are from the committed `episodes.json` files; transcripts were finished on 2026-12-14:

| Podcast (`folder_name`) | In the feed | Transcripts in the feed | We use | Our transcripts come from |
|---|---|---|---|---|
| Chat With Traders (`chat-with-traders`) | 342 | None | 150 (2020-02-28 to 2026-12-09) | Whisper |
| Top Traders Unplugged (`top-traders-unplugged`) | 990 | 229 link an **SRT** (1 link is dead), with wrong timestamps | 230 (2024-10-05 to 2026-12-09) | Whisper |
| Heart Rate Variability Podcast (`heart-rate-variability-podcast`) | 106 | 105 **VTT** | 106 | 105 VTT, 1 Whisper |
| Tech Won't Save Us (`tech-wont-save-us`) | 375 | 374 **VTT** | 375 | 374 VTT, 1 Whisper |
| **Total** | | | **861** | 382 Whisper, 479 VTT |

- **These 861 transcripts are committed** in `data/<podcast>/transcripts/` (Whisper by rhit-mclemoew on the Rose GPU cluster, `large-v3-turbo`, about 6 GPU-hours). How to run Whisper there: `phase_0_command_line_search/README.md`.
- **Whisper owners.** Lab 1 requires each of us to download the audio, run Whisper and merge the transcripts for our own share. Only the owner downloads a block's audio and runs Whisper on it; each owner moves their podcast's start date in `DATE_RANGES` and merges the transcripts in their own PR:

  | Owner | Episodes |
  |---|---|
  | rhit-mclemoew | The 861 above |
  | John-p-Webster | CWT #139–#188 (2017-08-24 to 2020-02-12) |
  | aadev151 | TTU 2024-04-13 to 2024-10-02 |
  | rhit-wellsdm | TTU 2023-10-21 to 2024-04-10 |
- One Heart Rate Variability episode is `audio/x-m4a`. Take the file extension from `audio_type`, as the slides say.
- Every episode in all four feeds has a unique `<guid>`.

## Pipeline: where we differ from the slides

- **Scripts live in `phase_0_command_line_search/`**, as in the slides.
- **Run scripts by path** from the repo root (`python phase_0_command_line_search/s1_discover.py`), not `python -m`, so the VS Code Run button works.
- **Podcast folders use `folder_name`** from `podcasts.json` (the slides call this the podcast slug).
- **Episode files are named by a hash of the RSS `guid`, not a title slug**: `hashlib.blake2b(guid.encode("utf-8"), digest_size=8).hexdigest()`, stored as `filename` in `episodes.json`. Titles get edited; a guid never changes. Never use Python's built-in `hash()`, which changes every run.
- **Top Traders Unplugged: the 230 episodes from 2024-10-05 to 2026-12-09, all through Whisper.** That's when its feed started having SRTs, but the SRT timestamps are wrong: checked against the audio on 2026-12-14, lines were often 20-30 s off, and 178 of 228 SRTs jump backwards in time. So s2 downloads TTU's audio and s3 ignores its SRT (`WHISPER_PODCASTS`).
- **Chat With Traders: only the 150 episodes from 2020-02-28 to 2026-12-09** (the newest 150 on 2026-12-13), to keep the Whisper work manageable. A fixed date range, not "newest N", so rerunning s1 never drops an episode that already has a transcript.
- **These rules are hardcoded in `s2_download.py`** (`WHISPER_PODCASTS` and `DATE_RANGES`). Change them there.
- **Transcript links are stored as `transcript_url` and `transcript_type`** (`vtt` or `srt`; both `null` when there's none) instead of the slides' `vtt_url`. s2 and s3 check the type, so a new format won't need a new field.
- **`s1_discover` always re-downloads the feeds** and rewrites `show.json` and `episodes.json`, like the course's example. Skipping would hide new episodes.
- **Commit a podcast's `feed.xml`, `show.json` and `episodes.json` together or not at all.** After an s1 run, discard them unless you mean to pick up new episodes. Each commit of the Top Traders feed adds about 13 MB to the repo's history, and an `episodes.json` must match the `feed.xml` next to it.
- **Transcripts use `filename`** (not the slides' `slug`), and SRT transcripts have `source` `feed_srt`.
- **Long VTT cues (Heart Rate Variability: up to 7 minutes) are split into ≤300-character sentences with times estimated by character position.** The feed only times the whole cue.
- **s3 also reads SRT** (commas in timestamps, cues wrapped over several lines, no speakers), joining the fragments into sentences (≤300 characters) and keeping the first cue's start and the last cue's end. No podcast uses SRT now.
- **PyAV is pinned to 15.1.0** (`requirements.txt`, from the course's Whisper setup guide). Newer PyAV breaks faster-whisper 1.2.1: PyAV 19 removed an option it uses, and every audio file fails.
- **Whisper device:** the slides' `device="mps"` is Apple-only. s3 uses `large-v3-turbo` on an NVIDIA GPU and `small.en` on a CPU (as the slides' notes say), and checks that cuBLAS loads before choosing the GPU; `--device` overrides it.

## Environment and secrets

- Teammates use different machines, including Windows. Give commands that work in PowerShell (`python`, not `python3`). Personal setup notes go in your own gitignored `CLAUDE.local.md`.
- Pass `encoding="utf-8"` when reading or writing text files; Windows' default encoding garbles non-ASCII characters.
- API keys and credentials go in a gitignored `.env`. This repo is public: no secrets, and no real names (use GitHub usernames).

## Long-running and paid operations

- **Ask before anything that costs money or creates cloud resources** (Gemini calls in a loop, cloud deploys), and **before any job likely to take more than about 10 minutes** (like Whisper beyond a quick `--limit 3` test). Say what it will do, how long it should take, what it could cost and how to stop it, then ask us once. Making sure we understand is your job: if our answer suggests we don't, explain again before going ahead.
- Shorter free jobs (a test run, a re-index) you can just run.
- Never propose services that bill by the hour whether used or not (Vertex AI Vector Search endpoints, VMs, Cloud SQL, functions with `min_instances > 0`). Use only scale-to-zero, pay-per-use services.

## Working with us

We're students building this to **learn**, so our understanding matters more than speed. Each of us needs to be able to explain every part of our code to the team and to Dr. Fisher.

- **Ask before design decisions:** architecture, data model, prompts, chunking, retrieval, evaluation. Offer two or three options with tradeoffs and a recommendation, and let us choose. Mechanics (boilerplate, config, renames, formatting) you can just do.
- **Explain why, not just what.** If we ask for something that's a bad idea, say so.
- **Build in small steps** we can read and run, not a whole feature from a one-line request.
- **Be honest.** Don't invent APIs or flags; check the installed version or the docs. Don't say something works unless you ran it.
- **Stay in scope.** Change only what the task needs. Don't rewrite teammates' code unless asked. Flag anything that affects them.
- After a change, say in a few lines what changed and how to test it.

## Code style

- Every Python script has a `main()` function and ends with `if __name__ == "__main__": main()`. Helper functions get short docstrings.

## Git rules (CSSE 417)

- `main` is protected. Every change goes on a **branch** and reaches `main` through a **pull request** approved by **at least two other teammates** (we're a team of 4). If someone is about to work on `main`, remind them to make a branch first.
- Never try to get around these rules: no force-pushing, no pushing to `main`, and never suggest turning off or editing the ruleset.
- Never run `git commit` or `git push`, and never create, approve or merge pull requests. The humans on this team do those in GitHub Desktop and on github.com.
- Read-only git commands (`status`, `diff`, `log`, `fetch`) are fine.
- You may resolve merge conflicts by editing the conflicted files. If you start a merge yourself, use `git merge --no-commit` so a human makes the merge commit.
- When asked to review a pull request, write the review comments in chat for a human to edit and post. Do not post them.
