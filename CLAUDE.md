# Podcast Transcript Search (CSSE 417, Team 07 "Computa")

A public web app that searches podcast transcripts and jumps the audio player to **the moment** a topic comes up. Answers use retrieval-augmented generation (RAG): our code finds the most relevant transcript chunks and sends them to Gemini in one prompt. **It is not an agent:** each answer is one stateless model call, and our code (not the model) decides what to retrieve.

## Phases

We're on **Phase 0**: RSS → transcripts → chunks → ChromaDB → command-line search, in `phase_0_command_line_search/`. Later phases add a Flask app with Gemini (Phase 1) and move it to Firebase and Google Cloud (Phase 2).

Each phase folder stands alone. Phase-specific notes go in a `CLAUDE.md` inside that phase's folder; read it before working on that phase.

## Podcasts

Our Lab 0 favorites (from the README of our [Git Workflow repo](https://github.com/CSSE417-AI-Apps/W2627-Git-Workflow-Team-07); full notes on every show we looked at are in its `podcasts/` folder):

| Podcast | RSS feed | Transcripts | Episodes |
|---|---|---|---|
| **Top Traders Unplugged** | `https://feeds.captivate.fm/top-traders-unplugged/` | `.srt` captions linked in the feed (`<podcast:transcript>`) | 228 with captions (March 2022 on) |
| **Heart Rate Variability Podcast** | `https://feeds.castos.com/oon5` | `.vtt` captions linked in the feed | 105 with captions (one more has a text transcript on its page) |
| **Chat With Traders** | `https://feeds.megaphone.fm/CWT9205947236` | Audio only, so Whisper | ~150 to start (~10 h of Whisper), 341 in total |

About 480 episodes to start. The two trading shows cover trading from two sides (fund managers and day/prop traders), which makes for questions that span both.

- **Top Traders Unplugged's captions are SRT, not VTT.** The course pipeline reads VTT, so `s3_transcribe.py` needs an SRT reader that produces the same segment shape. Only use its episodes that have `.srt` files; the older HTML-only transcripts and audio-only episodes are out of scope unless we decide otherwise.
- Check each feed for `<podcast:transcript>` before transcribing anything with Whisper.

## Pipeline (Phase 0)

Six scripts, `s1_discover.py` through `s6_search.py`, one per stage, following the course slides.

- Run each one from the repo root: `python -m phase_0_command_line_search.s6_search "..."`.
- A stage skips work that's already done, so a crash costs nothing.
- Keep timestamps through every stage, so a result can link to the exact minute.
- Whisper: `faster-whisper` with `large-v3-turbo` (about 17× realtime on a laptop GPU), only when there's no VTT.
- ChromaDB with its built-in `all-MiniLM-L6-v2` embeddings. Plain Python, no LangChain.
- TODO (team decision): chunk sizes and overlap, and how episode files are named.

## Environment and secrets

- Teammates use different machines. Don't assume one OS. Personal setup notes go in your own `CLAUDE.local.md`, which is gitignored.
- API keys and credentials go in a gitignored `.env`. This repo is public.
- Never commit audio or the ChromaDB folder; they're big. TODO: decide whether transcripts are committed (Whisper output is slow to remake).

## Long-running and paid operations

Some jobs take hours (Whisper over hundreds of episodes, a full re-index) or cost money (Gemini calls, cloud deploys, anything that creates cloud resources).

- **Before running one, make sure we understand it.** Say what it will do, how long it should take, what it could cost, and how to stop it. Then ask us once. Making sure we understand is your job: if our answer suggests we don't, explain again before going ahead.
- Test on a small sample first (`--limit 3`), and say how long it took before suggesting the full run.
- Never propose services that bill by the hour whether used or not (Vertex AI Vector Search endpoints, VMs, Cloud SQL, functions with `min_instances > 0`). Use only scale-to-zero, pay-per-use services.

## Working with us

Treat us as capable colleagues, not students to tutor.

- **Ask before design decisions:** architecture, data model, prompts, chunking, retrieval, evaluation. Offer options with tradeoffs and a recommendation. Mechanics (boilerplate, config, renames, formatting) you can just do.
- **Be honest.** Don't invent APIs or flags; check the installed version or the docs. Don't say something works unless you ran it.
- **Stay in scope.** Change only what the task needs. Don't rewrite teammates' code unless asked. Flag anything that affects them.
- After a change, say in a few lines what changed and how to test it.

## Code style

- Every Python script has a `main()` function and ends with `if __name__ == "__main__": main()`. Helper functions get short docstrings.

## Git rules (CSSE 417)

- `main` is protected. Every change goes on a **branch** and reaches `main` through a **pull request** that two teammates approve. If someone is about to work on `main`, remind them to make a branch first.
- Never try to get around these rules: no force-pushing, no pushing to `main`, and never suggest turning off or editing the ruleset.
- Never run `git commit` or `git push`, and never create, approve or merge pull requests. The humans on this team do those in GitHub Desktop and on github.com.
- Read-only git commands (`status`, `diff`, `log`, `fetch`) are fine.
- You may resolve merge conflicts by editing the conflicted files. If you start a merge yourself, use `git merge --no-commit` so a human makes the merge commit.
- When asked to review a pull request, write the review comments in chat for a human to edit and post. Do not post them.
