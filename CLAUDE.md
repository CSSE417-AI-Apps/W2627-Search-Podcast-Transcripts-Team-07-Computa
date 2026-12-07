# Podcast Transcript Search (CSSE 417, Team 07 "Computa")

A public web app that searches podcast transcripts and jumps the audio player to **the moment** a topic comes up. Answers use retrieval-augmented generation (RAG): our code finds the most relevant transcript chunks and sends them to Gemini in one prompt. **It is not an agent:** each answer is one stateless model call, and our code (not the model) decides what to retrieve.

## Phases

| Phase | What | Folder |
|---|---|---|
| **0 (current)** | RSS → transcripts → chunks → ChromaDB → command-line search | `phase_0_command_line_search/` |
| 1 | Local Flask app with Gemini answers | `phase_1_local_flask_app/` |
| 2 | The same app on Firebase and Google Cloud (Vertex AI) | TBD |

Each phase folder stands alone: no shared module across phases, so some duplication is fine. Phase-specific notes go in a `CLAUDE.md` inside that phase's folder; read it before working on that phase.

## Podcasts

Our Lab 0 favorites (details for every show we looked at are in the `podcasts/` folder of our [Git Workflow repo](https://github.com/CSSE417-AI-Apps/W2627-Git-Workflow-Team-07)):

| Podcast | RSS feed | Transcripts | Episodes |
|---|---|---|---|
| **Top Traders Unplugged** | `https://feeds.captivate.fm/top-traders-unplugged/` | `.srt` captions linked in the feed | 228 with captions |
| **Heart Rate Variability Podcast** | `https://feeds.castos.com/oon5` | `.vtt` captions linked in the feed | 105 with captions |
| **Chat With Traders** | `https://feeds.megaphone.fm/CWT9205947236` | Audio only, so Whisper | ~150 to start, 341 in total |

- **Top Traders Unplugged publishes SRT, not VTT.** The course pipeline only reads VTT. `s1_discover.py` should record the caption URL and its type (from `<podcast:transcript type="...">`), and `s3_transcribe.py` needs an SRT reader that outputs the same segment shape as the VTT reader. Only use its episodes that have `.srt` files.
- Check each feed for `<podcast:transcript>` before transcribing anything with Whisper.

## Data layout (Phase 0)

Follows the Phase 0 slides. Everything lives under `data/`:

```
data/
  podcasts.json                              hand-written: slug, title, feed_url, enabled  [committed]
  {podcast}/episodes.json                    s1: one dict per episode                      [committed]
  {podcast}/raw_transcripts/{slug}.vtt|.srt  s2: the feed's captions, as published         [gitignored]
  {podcast}/audio/{slug}.mp3|.m4a            s2: only when there are no captions           [gitignored]
  {podcast}/transcripts/{slug}.json          s3: {slug, source, text, segments}            [committed]
  {podcast}/chunks/{size}/{slug}.json        s4: one folder per chunk size                 [gitignored]
  chromadb/                                  s5: one collection per chunk size             [gitignored]
  logs/                                      long runs                                     [gitignored]
```

Rule of thumb: commit what's slow to make (transcripts, since Whisper takes hours), ignore what's big (audio, ChromaDB) or quick to rebuild (captions, chunks).

## Pipeline conventions

- One script per stage, `s1_discover.py` through `s6_search.py`. Run each one from the repo root as a module: `python -m phase_0_command_line_search.s6_search "..."`.
- A stage reads the previous stage's folder and writes its own. It **skips finished work**, so a crash costs nothing. Support `--limit N`, `--force` and `--podcast SLUG` where they make sense.
- Downloads stream to `{file}.part` and are renamed only when complete, so a half-downloaded file is never mistaken for a finished one.
- Keep timestamps through every stage. Chunks group whole transcript segments (never split one), so a chunk's `start` and `end` are exact and a result can link to `audio_url#t=SECONDS`.
- Whisper: `faster-whisper` with `large-v3-turbo`, only for episodes with no captions.
- ChromaDB with its built-in `all-MiniLM-L6-v2` embeddings. Chroma metadata values are strings, numbers or booleans only; copy the episode's title, date and `audio_url` onto every chunk.
- Show users **similarity** (`1 − distance`), never raw distance.
- Plain Python and the plain `chromadb` client. No LangChain. One `requirements.txt` at the repo root.

## Environment and secrets

- Teammates use different machines. Don't assume one OS, and give commands that work on Windows too. Personal setup notes go in your own `CLAUDE.local.md`, which is gitignored.
- API keys and credentials go in a gitignored `.env`. This repo is public: no secrets, and no real names or emails (use GitHub usernames).

## Paid operations

- **Never run anything that spends money or creates cloud resources without asking first:** `firebase deploy`, `gcloud ... create`, enabling APIs, anything that calls Gemini in a loop. Say what it does, roughly what it costs and how to stop it.
- Never propose services that bill by the hour whether used or not (Vertex AI Vector Search endpoints, VMs, Cloud SQL, functions with `min_instances > 0`). Use only scale-to-zero, pay-per-use services.

## Working with us

We're students building this to **learn**, so our understanding matters more than speed. Each of us needs to be able to explain every part of our code to the team and to Dr. Fisher.

- **Ask before design decisions:** architecture, data model, prompts, chunking, retrieval, evaluation. Offer two or three options with tradeoffs and a recommendation, and let us choose. Mechanics (boilerplate, config, renames, formatting) you can just do.
- **Explain why, not just what.** Point out the lines worth understanding. If we ask for something that's a bad idea, say so.
- **Build in small steps** we can read and run, not a whole feature from a one-line request.
- **Be honest.** Don't invent APIs or flags; check the installed version or the docs. Don't say something works unless you ran it.
- **Stay in scope.** Change only what the task needs. Don't rewrite teammates' code unless asked. Flag anything that affects them.
- After a change, say in a few lines what changed and how to test it.

## Code style

- Every Python script has a `main()` function and ends with `if __name__ == "__main__": main()`. Helper functions get short docstrings.

## Git rules (CSSE 417)

- `main` is protected. Every change goes on a **branch** and reaches `main` through a **pull request** approved by **at least two other teammates**. We're a team of 4, so the author doesn't need to wait for everyone. If someone is about to work on `main`, remind them to make a branch first.
- Never try to get around these rules: no force-pushing, no pushing to `main`, and never suggest turning off or editing the ruleset.
- Never run `git commit` or `git push`, and never create, approve or merge pull requests. The humans on this team do those in GitHub Desktop and on github.com.
- Read-only git commands (`status`, `diff`, `log`, `fetch`) are fine.
- You may resolve merge conflicts by editing the conflicted files. If you start a merge yourself, use `git merge --no-commit` so a human makes the merge commit.
- When asked to review a pull request, write the review comments in chat for a human to edit and post. Do not post them.

## Open questions for the team

- Chunk sizes and overlap. The slides use 500 characters (100 overlap) and 1000 (150 overlap); start there unless we decide otherwise.
- How `{slug}` is made for episode files. Jarvis uses a hash of the RSS `guid`, which never changes even if a title is edited.
- Phase 2 folder name.
