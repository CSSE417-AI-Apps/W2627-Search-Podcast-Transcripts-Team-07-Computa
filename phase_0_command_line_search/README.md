# Phase 0: command-line search

Run every script from the repo root.

## s2_download.py

Downloads each episode's transcript from the feed, or its audio when the feed has none:

- Transcript (VTT or SRT) → `data/<podcast>/raw_transcripts/<filename>.vtt` (or `.srt`)
- Audio → `data/<podcast>/audio/<filename>.mp3` (or `.m4a`, from `audio_type`), **only with `--audio`**

Audio is big, and only a podcast's owner needs it (to run Whisper). So a plain run downloads only transcripts, and counts the episodes that would need audio in the summary's **Need audio** column.

Run `s1_discover.py` first: s2 reads `data/<podcast>/episodes.json`. The list of podcasts always comes from `data/podcasts.json`.

It never redoes work. An episode is skipped if `transcripts/<filename>.json` exists, or if its raw transcript or audio is already downloaded. Downloads go to a `.part` file that is renamed only when complete, so a stopped run never leaves a half file that looks finished. Just rerun it.

Not every episode is used (see `CLAUDE.md`). Fixed date ranges, so new episodes don't change them: Chat With Traders uses its 150 episodes from 2020-02-28 to 2026-12-09, and Top Traders Unplugged its 230 from 2024-10-05 to 2026-12-09. Top Traders Unplugged's SRT timestamps are wrong, so s2 downloads its **audio** (with `--audio`) and s3 runs Whisper, ignoring the SRT.

### Options

| Option | What it does |
|---|---|
| *(podcast name)* | Only this podcast, by its `folder_name` in `podcasts.json`. A wrong name prints the valid ones. |
| `--audio` | Also download audio for episodes with no transcript (and for every Top Traders Unplugged episode). Use it only for **your own** podcast. |
| `--limit N` | Download at most N episodes in total, spread across the podcasts. |
| `--force` | Download again even if the file (or the transcript) is already there. |

### Examples

```powershell
python phase_0_command_line_search/s2_download.py                              # transcripts, every podcast
python phase_0_command_line_search/s2_download.py tech-wont-save-us            # one podcast
python phase_0_command_line_search/s2_download.py --limit 4                    # quick test
python phase_0_command_line_search/s2_download.py chat-with-traders --audio --limit 2  # test 2 audio downloads
python phase_0_command_line_search/s2_download.py chat-with-traders --audio    # your podcast's audio
python phase_0_command_line_search/s2_download.py tech-wont-save-us --force    # download again
```

Each download prints a progress line (`[12/378] ...`). At the end it prints a table per podcast (episodes, downloaded, skipped, failed, need audio), the run time and the GB downloaded. A download that comes in shorter than the server's `Content-Length` counts as failed, so a cut-off file is never kept. A failed download is counted and the run goes on; rerun to try it again.

Only use `--audio` for **your own** podcast: the person responsible for a podcast downloads its audio and runs Whisper on it.

### Long runs

Audio is about 60 MB per hour of episode, so a podcast's audio can take a long time. If the computer sleeps, the run stops.

**Windows:** set **Settings → System → Power → Sleep** to *Never* while plugged in, then set it back when the run ends. (PowerToys Awake also works.) To keep a log as well:

```powershell
mkdir -Force data/logs
python -u phase_0_command_line_search/s2_download.py chat-with-traders --audio 2>&1 | Tee-Object data/logs/s2_download.log
```

**Mac:** put `caffeinate -i` in front of the command. It stops idle sleep only while the command runs. Keep it plugged in with the lid open. To keep a log as well:

```bash
mkdir -p data/logs
caffeinate -i python -u phase_0_command_line_search/s2_download.py chat-with-traders --audio 2>&1 | tee data/logs/s2_download.log
```

`-u` makes Python print right away, so the log fills in live. Stopped anyway? Rerun: it skips what's already downloaded.

## s3_transcribe.py

Turns each downloaded file into `data/<podcast>/transcripts/<filename>.json`, which **is committed**:

| Downloaded by s2 | What s3 does | `source` in the JSON |
|---|---|---|
| `raw_transcripts/<filename>.vtt` | Converts it (seconds) | `feed_vtt` |
| `raw_transcripts/<filename>.srt` | Converts it (seconds) | `feed_srt` |
| `audio/<filename>.mp3` | Runs Whisper (minutes) | `faster-whisper <model>` |

Every transcript starts with **header lines** at 0:00 (speaker `Episode info`): the episode's title and description, so searches for a title or a guest find the episode.

- **VTT:** one segment per cue, with the speaker if the feed names one (`SPEAKER_00`). A cue over 300 characters is split into sentences. The feed only times the whole cue, so each sentence's time is **estimated** from where it sits in the cue. (Heart Rate Variability's cues can be 7 minutes long.)
- **SRT:** cues that are fragments of a sentence are **joined into sentences** (up to 300 characters), keeping exact times. No speakers. No podcast uses SRT now (Top Traders Unplugged's SRT timestamps are wrong, so it goes through Whisper).
- **Whisper:** `faster-whisper`, with `large-v3-turbo` on an NVIDIA GPU or `small.en` on a CPU. No speakers. If a GPU is found but its CUDA library (cuBLAS) isn't installed, s3 says so and uses the CPU, without downloading the GPU model first.

Whisper only runs on audio you downloaded with `s2_download.py <podcast> --audio`, so teammates without audio only convert. Install it with `pip install -r requirements.txt`.

### Options

| Option | What it does |
|---|---|
| *(podcast name)* | Only this podcast. |
| `--limit N` | Transcribe at most N episodes. |
| `--force` | Redo transcripts that already exist. |
| `--model NAME` | Use another Whisper model, like `tiny.en` for a quick test. |
| `--device cuda` or `cpu` | Run Whisper there instead of choosing automatically. |

### Examples

```powershell
python phase_0_command_line_search/s3_transcribe.py                                          # convert everything downloaded
python phase_0_command_line_search/s3_transcribe.py tech-wont-save-us --limit 2              # quick test
python phase_0_command_line_search/s3_transcribe.py chat-with-traders --limit 1 --model tiny.en  # quick Whisper test
python phase_0_command_line_search/s3_transcribe.py chat-with-traders                        # the long Whisper run
```

The summary shows, per podcast: converted, Whisper, skipped (transcript already there), not downloaded (run s2 first) and failed.

**Ctrl-C** finishes the current episode and stops; press it again to stop right away. Rerun the same command to continue. The long-run advice for s2 above applies here too (log to `data/logs/s3_transcribe.log`).

## Whisper on the Rose GPU cluster

This is how our 380 Whisper transcripts were made (Chat With Traders and Top Traders Unplugged, about 6 GPU-hours at roughly 72x realtime). The cluster uses Slurm; the `gpu` partition has NVIDIA L40S and Quadro RTX 6000 cards. It has no CUDA modules, so NVIDIA's libraries come from pip.

**Once, on the login node** (`ssh <username>@slurm.csse.rose-hulman.edu`):

```bash
git clone https://github.com/CSSE417-AI-Apps/W2627-Search-Podcast-Transcripts-Team-07-Computa.git computa
cd computa
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"
mkdir -p data/logs
```

**A job script**, `run_cwt.sbatch` in `computa/` (change the podcast name for another one):

```bash
#!/bin/bash
#SBATCH -J cwt-whisper
#SBATCH -p gpu
#SBATCH --gres=gpu:1
#SBATCH -c 4
#SBATCH --mem=16G
#SBATCH -t 8:00:00
#SBATCH -o data/logs/cwt-%j.log
cd ~/computa
source .venv/bin/activate
export LD_LIBRARY_PATH=$(echo $VIRTUAL_ENV/lib/python3.11/site-packages/nvidia/{cublas,cudnn}/lib | tr " " ":")
python -u phase_0_command_line_search/s2_download.py chat-with-traders --audio
python -u phase_0_command_line_search/s3_transcribe.py chat-with-traders
```

- `sbatch run_cwt.sbatch` submits it; you can log out while it runs. `squeue -u $USER` shows it, `tail -f data/logs/cwt-*.log` follows it, `scancel <job>` stops it. A rerun skips finished episodes.
- `LD_LIBRARY_PATH` points at the pip-installed cuBLAS and cuDNN. Without it, s3 falls back to the CPU. (`python3.11` in the path is the cluster's Python version.)
- `--mem=16G` matters: with Slurm's default memory, loading `large-v3-turbo` is killed (out of memory). Add it to `srun` too.
- The GPU nodes can reach the internet, so the job downloads the audio and the model itself.
- Copy the transcripts back to your computer to commit them, for example in PowerShell: `scp -r <username>@slurm.csse.rose-hulman.edu:~/computa/data/chat-with-traders/transcripts data/chat-with-traders/`
