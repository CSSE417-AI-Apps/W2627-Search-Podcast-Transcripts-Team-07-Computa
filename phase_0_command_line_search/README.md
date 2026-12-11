# Phase 0: command-line search

Run every script from the repo root.

## s2_download.py

Downloads each episode's transcript from the feed, or its audio when the feed has none:

- Transcript (VTT or SRT) → `data/<podcast>/raw_transcripts/<filename>.vtt` (or `.srt`)
- Audio → `data/<podcast>/audio/<filename>.mp3` (or `.m4a`, from `audio_type`)

Run `s1_discover.py` first: s2 reads `data/<podcast>/episodes.json`. The list of podcasts always comes from `data/podcasts.json`.

It never redoes work. An episode is skipped if `transcripts/<filename>.json` exists, or if its raw transcript or audio is already downloaded. Downloads go to a `.part` file that is renamed only when complete, so a stopped run never leaves a half file that looks finished. Just rerun it.

Not every episode is used (see `CLAUDE.md`): Top Traders Unplugged only downloads its episodes with an SRT, and Chat With Traders only its newest 150.

### Options

| Option | What it does |
|---|---|
| *(podcast name)* | Only this podcast, by its `folder_name` in `podcasts.json`. A wrong name prints the valid ones. |
| `--limit N` | Download at most N episodes in total, spread across the podcasts. |
| `--force` | Download again even if the file (or the transcript) is already there. |

### Examples

```powershell
python phase_0_command_line_search/s2_download.py                              # every podcast
python phase_0_command_line_search/s2_download.py tech-wont-save-us            # one podcast
python phase_0_command_line_search/s2_download.py --limit 4                    # quick test
python phase_0_command_line_search/s2_download.py chat-with-traders --limit 3  # test 3 audio downloads
python phase_0_command_line_search/s2_download.py tech-wont-save-us --force    # download again
```

Each download prints a progress line (`[12/378] ...`). At the end it prints a table per podcast (episodes, downloaded, skipped, failed), the run time and the GB downloaded. A failed download is counted and the run goes on; rerun to try it again.

Only download audio for **your own** podcast: the person responsible for a podcast downloads its audio and runs Whisper on it.

### Long runs

Audio is about 60 MB per hour of episode, so a podcast's audio can take a long time. If the computer sleeps, the run stops.

**Windows:** set **Settings → System → Power → Sleep** to *Never* while plugged in, then set it back when the run ends. (PowerToys Awake also works.) To keep a log as well:

```powershell
python -u phase_0_command_line_search/s2_download.py chat-with-traders 2>&1 | Tee-Object data/s2_download.log
```

**Mac:** put `caffeinate -i` in front of the command. It stops idle sleep only while the command runs. Keep it plugged in with the lid open. To keep a log as well:

```bash
caffeinate -i python -u phase_0_command_line_search/s2_download.py chat-with-traders 2>&1 | tee data/s2_download.log
```

`-u` makes Python print right away, so the log fills in live. Stopped anyway? Rerun: it skips what's already downloaded.
