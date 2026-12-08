# Podcast Transcript Search (CSSE 417, Team 07 "Computa")

A public web app that searches podcast transcripts and jumps the audio player to **the moment** a topic comes up. Answers use retrieval-augmented generation (RAG): our code finds the most relevant transcript chunks and sends them to Gemini in one prompt. **It is not an agent:** each answer is one stateless model call, and our code decides what to retrieve.

## Source material

- [Lab 1 instructions](https://github.com/CSSE417-AI-Apps/documents/blob/main/Labs/Lab_1_Search_Podcast_Transcripts.md) (still a draft: don't guess at missing milestones or grading; ask us).
- [Phase 0 slides](https://github.com/CSSE417-AI-Apps/documents/blob/main/Slides/P1_Podcast_Search/Phase_0_Chunking_and_Vector_Search.md): the stage-by-stage design for s1–s6. **Follow them.** This file only records what's different for our team.
- Team 01 Jarvis's [CLAUDE.md](https://github.com/CSSE417-AI-Apps/W2627-Search-Podcast-Transcripts-TEAM-01-Jarvis/blob/main/CLAUDE.md) is the instructors' reference team. Where the slides and Jarvis differ, ask us which to follow.

## Phases

We're on **Phase 0**: RSS → transcripts → chunks → ChromaDB → command-line search. Phase 1 adds a local Flask app with Gemini; Phase 2 moves it to Firebase and Google Cloud. Each phase folder stands alone, and phase-specific notes go in a `CLAUDE.md` inside that folder.

## Podcasts

`data/podcasts.json` lists them, with fields `folder_name`, `title`, `feed_url` (no `enabled`: to skip a podcast, remove it). Checked against the live feeds on 2026-12-08:

| Podcast (`folder_name`) | Episodes | Transcripts in the feed |
|---|---|---|
| Top Traders Unplugged (`top-traders-unplugged`) | 989 | 228 have **SRT**; 134 HTML only; the rest none |
| Heart Rate Variability Podcast (`heart-rate-variability-podcast`) | 106 | 105 **VTT**; 1 has none (20 min) |
| Chat With Traders (`chat-with-traders`) | 341 | None: audio only, so Whisper |

- **The slides only handle VTT.** Top Traders Unplugged's SRT needs its own reader in s3 that produces the same segments as the VTT reader. Its SRT uses commas in timestamps (`00:00:01,360`), wraps a cue over several lines, and has no speaker names.
- One Heart Rate Variability episode is `audio/x-m4a`. Take the file extension from `audio_type`, as the slides say.
- Every episode in all three feeds has a unique `<guid>`.

## Pipeline: where we differ from the slides

- **Scripts live in `phase_0_command_line_search/`**, as in the slides and Jarvis.
- **Podcast folders use `folder_name`** from `podcasts.json` (the slides call this the podcast slug).
- **Episode files are named by a hash of the RSS `guid`, not a title slug** (same as Jarvis): `hashlib.blake2b(guid.encode("utf-8"), digest_size=8).hexdigest()`, stored as `filename` in `episodes.json`. Titles get edited; a guid never changes. Never use Python's built-in `hash()`, which changes every run.
- **Top Traders Unplugged: only the 228 episodes with SRT.** With the other two shows that's ~480 episodes, past the slides' 200+.
- **`s1_discover` always re-downloads the feeds** and rewrites `episodes.json`, as the slides' notes say. Skipping would hide new episodes.
- **Long or paid jobs:** see below. The slides' `device="mps"` for Whisper is Apple-only; the slides' notes say use `device="auto"` elsewhere and `small.en` on a CPU.

## Environment and secrets

- Teammates use different machines, including Windows. Give commands that work in PowerShell (`python`, not `python3`). Personal setup notes go in your own gitignored `CLAUDE.local.md`.
- Pass `encoding="utf-8"` when reading or writing text files; Windows' default encoding garbles non-ASCII characters.
- API keys and credentials go in a gitignored `.env`. This repo is public: no secrets, and no real names (use GitHub usernames).

## Long-running and paid operations

Some jobs take hours (Whisper, a full re-index) or cost money (Gemini calls in a loop, cloud deploys, anything that creates cloud resources).

- **Before running one, make sure we understand it.** Say what it will do, how long it should take, what it could cost and how to stop it. Then ask us once. Making sure we understand is your job: if our answer suggests we don't, explain again before going ahead.
- Test on a small sample first (`--limit 3`) and report how long it took before suggesting the full run.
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

- `main` is protected. Every change goes on a **branch** and reaches `main` through a **pull request** approved by **two other teammates** (we're a team of 4). If someone is about to work on `main`, remind them to make a branch first.
- Never try to get around these rules: no force-pushing, no pushing to `main`, and never suggest turning off or editing the ruleset.
- Never run `git commit` or `git push`, and never create, approve or merge pull requests. The humans on this team do those in GitHub Desktop and on github.com.
- Read-only git commands (`status`, `diff`, `log`, `fetch`) are fine.
- You may resolve merge conflicts by editing the conflicted files. If you start a merge yourself, use `git merge --no-commit` so a human makes the merge commit.
- When asked to review a pull request, write the review comments in chat for a human to edit and post. Do not post them.

## Open questions for the team

Don't decide these yourself; ask us.

- Run scripts with `python -m` (slides) or by path (Jarvis, so the VS Code Run button works)?
- Commit `feed.xml` (Jarvis) or gitignore it (PR #5; ours are up to 12 MB)?
- Store the SRT link as `srt_url` next to `vtt_url`?
- Chat With Traders: newest ~150 episodes first?
