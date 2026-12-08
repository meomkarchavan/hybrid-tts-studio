# hybrid-tts-studio (`Kokoro-82M` Local CPU + `Qwen3-TTS` Colab CUDA)

A standalone, self-contained voiceover & script-to-audio studio repo with bundled Antigravity/AI skills:

- **Cloned Voice (`--engine clone` / `--voice my_voice`):** Runs **Qwen3-TTS-12Hz-1.7B-Base** on a free **Google Colab T4/L4/A100 CUDA GPU** (`float16` on T4, `bfloat16` on Ampere+), with per-line disk caching and automatic local stitching.
- **Built-in Studio Voices (`--engine kokoro` / `--voice am_michael`, `af_heart`, etc.):** Runs **Kokoro-82M ONNX** locally on **Windows CPU** in ~1–3 seconds (no Colab needed).
- **Bundled Skills Pack (`skills/`):**
  1. [`youtube-scriptwriting`](skills/youtube-scriptwriting/SKILL.md) — Turn raw ideas into retention-optimized YouTube scripts.
  2. [`script-to-qwen-tts`](skills/script-to-qwen-tts/SKILL.md) — Convert YouTube scripts into normalized, paced `=== s001 | pause after: 800 ms ===` blocks with `EMOTION:` and `INSTRUCT:` tags.
  3. [`hybrid-tts`](skills/hybrid-tts/SKILL.md) — Synthesize those blocks (or standard `.txt` / `script.json` files) into studio-normalized 24 kHz WAV + `lines.json`.

---

## Quick Get Started (Human Setup)

### 1. Local Setup (One-Time)
1. **Python & Packages:** Ensure Python 3.10+ (or `uv`) and `ffmpeg` are installed, then install local dependencies into `D:\code\shorts\dml_env` (or your own `.venv` and update `PY_BIN` in `run.bat` / `clean.bat`):
   ```cmd
   uv pip install --python D:\code\shorts\dml_env\Scripts\python.exe -r requirements-local.txt
   ```
2. **Kokoro Models (for local CPU voices):** Place `kokoro-v1.0.onnx` and `voices-v1.0.bin` in `kokoro/` (or `../standalone_tts/kokoro/` or `%USERPROFILE%\.faceless-shorts\kokoro\`).
3. **Install Antigravity Skills:**
   ```cmd
   install_skills.bat
   ```
4. **Test Local CPU Voice (no Colab needed):**
   ```cmd
   run.bat --engine kokoro --voice am_michael --text "Hello world, hybrid TTS is ready." --output "test.wav"
   ```

### 2. Cloned Voice Setup (Google Colab T4 GPU)

#### Option A — Automated One-Click Launcher (`google-colab-cli` via WSL2, Recommended)
1. **One-time WSL2 setup** (inside Ubuntu WSL2, since `google-colab-cli` only supports Linux/macOS):
   ```bash
   uv tool install --with keyrings.alt google-colab-cli
   ```
2. **Configure voice sample (optional):** Copy `.env.example` to `.env` and set `VOICE_SAMPLE_PATH` (or let `start_colab.bat` prompt you and save it to `.env` automatically).
3. **Launch:** Double-click `start_colab.bat` (or run `start_colab.bat L4` for L4 GPU).
   - On first run, complete the Google OAuth sign-in URL printed in the terminal.
   - It creates/reuses the `hybrid-tts` Colab GPU session, installs dependencies, uploads `colab_server.py` + your voice sample, starts the server + `localtunnel`, and **automatically saves the URL to `.colab_url`**.
4. **Generate:** Keep that window open and run:
   ```cmd
   run.bat --text "[thoughtful] Testing my cloned voice." --output "clone_test.wav"
   ```
5. **Stop when done:** Double-click `stop_colab.bat` to shut down the Colab VM.

#### Option B — Manual Notebook (`colab_tts.ipynb`)
1. Open `colab_tts.ipynb` in Google Colab (`Runtime -> Change runtime type -> T4 GPU`).
2. Run the install cell, then upload `colab_server.py` and your `voice_sample.m4a`.
3. Run the server + tunnel cell and copy the printed `https://....loca.lt` URL.
4. Save the URL locally and generate:
   ```cmd
   set_colab_url.bat https://<your-tunnel>.loca.lt
   run.bat --text "[thoughtful] Testing my cloned voice." --output "clone_test.wav"
   ```

---

## AI Agent Auto-Setup (Copy-Paste Prompt or Agent Runbook)

If you ask an AI coding agent (Antigravity, Claude Code, Cursor, etc.) to *"Set up this `hybrid-tts-studio` repo for me"*, it should follow these exact steps:

1. **Check Prerequisites:**
   - Verify `ffmpeg` is on `PATH` (`ffmpeg -version`). If missing on Windows, install via `winget install Gyan.FFmpeg`.
   - Check if `D:\code\shorts\dml_env\Scripts\python.exe` exists; if not, create a Python 3.11 venv (`uv venv .venv --python 3.11`) and update `PY_BIN` in `run.bat` and `clean.bat` to point to it.
2. **Install Python Dependencies:**
   - Run `uv pip install --python <PY_BIN> -r requirements-local.txt` (or `pip install -r requirements-local.txt`).
3. **Verify Kokoro Model Weights:**
   - Check `kokoro/`, `../standalone_tts/kokoro/`, and `%USERPROFILE%\.faceless-shorts\kokoro\` for `kokoro-v1.0.onnx` and `voices-v1.0.bin`.
   - If missing, download them into `kokoro/` from the `kokoro-onnx` v1.0 release (`kokoro-v1.0.onnx` and `voices-v1.0.bin`).
4. **Install Skills Pack:**
   - Run `install_skills.bat` to copy `youtube-scriptwriting`, `script-to-qwen-tts`, and `hybrid-tts` into `%USERPROFILE%\.gemini\config\skills\`.
5. **Verify Installation:**
   - Run `run.bat --list-voices` (must exit 0).
   - Run `run.bat --engine kokoro --voice am_michael --text "Setup test." --output "_setup_test.wav"` and verify `_setup_test.wav` is created, then delete `_setup_test.wav`.
   - Run `clean.bat --help` (must exit 0).
6. **Hand Off Colab Step to User:**
   - Tell the user to open `colab_tts.ipynb` in Google Colab (T4 GPU), upload `colab_server.py` + `voice_sample.m4a`, and paste back the `https://....loca.lt` URL so the agent can run `set_colab_url.bat <url>` and test cloned voice synthesis.

---

## Directory Structure

```text
hybrid-tts-studio/
├── generate.py                # Hybrid CLI (Local Kokoro CPU + Remote Colab CUDA + chunk cache)
├── colab_server.py            # FastAPI Qwen3-TTS CUDA server for Google Colab
├── colab_launch_remote.py     # Remote runner executed on Colab via `colab exec`
├── colab_tts.ipynb            # Manual Google Colab T4 GPU notebook (fallback)
├── start_colab.bat            # One-click Colab GPU launcher (via WSL2 + google-colab-cli)
├── start_colab.sh             # WSL2 automation script (provisions, uploads, sets .colab_url)
├── stop_colab.bat             # Stops the active `hybrid-tts` Colab session
├── .env.example               # Template for VOICE_SAMPLE_PATH, VOICE_REF_TEXT, COLAB_GPU
├── run.bat                    # Windows runner (uses D:\code\shorts\dml_env\Scripts\python.exe)
├── clean_audio.py             # Optional post-process cleaner (DSP denoise, clarity EQ, pause trim)
├── clean.bat                  # Standalone audio cleaner wrapper
├── set_colab_url.bat          # Saves the Colab tunnel URL to .colab_url
├── install_skills.bat         # Installs all 3 skills into %USERPROFILE%\.gemini\config\skills\
├── requirements-local.txt     # Local Python dependencies (numpy, soundfile, kokoro-onnx)
├── requirements-colab.txt     # Colab Python dependencies (qwen-tts, fastapi, uvicorn, ...)
└── skills/
    ├── youtube-scriptwriting/ # Scriptwriting workflow skill
    ├── script-to-qwen-tts/    # Script normalization & block export skill + helper scripts
    └── hybrid-tts/            # Voice synthesis skill for Antigravity
```

---

## Quick Start

### 1. Install the Skills Pack (Antigravity)
Run once to install `youtube-scriptwriting`, `script-to-qwen-tts`, and `hybrid-tts` into `%USERPROFILE%\.gemini\config\skills\`:
```cmd
install_skills.bat
```

### How to Use the Skills Workflow
You have **two ways** to go from idea to audio:

- **Path A — Direct (Recommended for ready-to-read scripts):**  
  `youtube-scriptwriting` → `hybrid-tts`
  1. Use `youtube-scriptwriting` to turn your raw topic/notes into a script (with optional `[emotion]` tags per paragraph).
  2. Feed that `.txt` file **directly** into `hybrid-tts` (`run.bat --file "script.txt" --output "narration.wav"`). Paragraph-flow mode (`--split paragraph`) handles natural pacing automatically.

- **Path B — Fine-Grained Block Control (Optional):**  
  `youtube-scriptwriting` → `script-to-qwen-tts` → `hybrid-tts`
  1. Run your script through `script-to-qwen-tts` if you want normalized numbers/acronyms and editable `=== s001 | pause after: 800 ms ===` blocks with `EMOTION:` and `INSTRUCT:` lines.
  2. Review/edit the blocks as needed, then run `run.bat --file "script_blocks.txt" --output "narration.wav" --lines-json "lines.json"`.

### 2. Start the Colab GPU Server (for Cloned Voice)
- **Automated (Recommended):** Double-click `start_colab.bat` (uses `.env` for `VOICE_SAMPLE_PATH` and automatically writes `.colab_url`). Double-click `stop_colab.bat` when finished.
- **Manual fallback:** Open `colab_tts.ipynb` in Google Colab (T4 GPU), upload `colab_server.py` + `voice_sample.m4a`, run the server + tunnel cell, then run `set_colab_url.bat https://<your-tunnel>.loca.lt`.

*(Note: `colab_server.py` uses `torch.float16` on T4 for ~2.4x–2.7x real-time speed and `bfloat16` on L4/A100.)*

---

## How to Clone Your Voice

Qwen3-TTS (`x_vector_only_mode=False`) clones both your **vocal timbre** and your **speaking pace/cadence** from a single 10–15 second reference clip.

### Recommended Text to Read (~12–15 seconds, natural YouTube pace)
Read this at a relaxed, steady commentary pace (~140 WPM—don't rush):

> *"Hey everyone, welcome back. Today we are taking a closer look at something most people scroll right past. Even though it affects almost every match you play. Take a second to think about it, because once you notice the pattern, it's really hard to unsee. Let's break it down."*

*(This exact text is already set as `DEFAULT_REF_TEXT` in `colab_server.py`.)*

### Step-by-Step Setup
1. **Record clean audio:** Sit ~6 inches from your mic in a quiet room (no music/echo) and save as `voice_sample.m4a` (or `.wav`).
2. **Match the transcript:** If you change any words while reading, update `DEFAULT_REF_TEXT` in `colab_server.py` (or set the `VOICE_REF_TEXT` environment variable) to match **word-for-word**.
3. **Upload to Colab:** Upload `voice_sample.m4a` alongside `colab_server.py` in `colab_tts.ipynb` (if using `.wav`, set `VOICE_SAMPLE_PATH=/content/voice_sample.wav`).
4. **Adjusting pace:** If generated audio sounds too fast or too slow, re-record `voice_sample.m4a` at the exact speed you want—the model mirrors the reference clip's tempo.

### 3. Generate Audio

#### Supported Script Formats (Auto-Detected)
`generate.py` supports all 3 `.txt` formats with `--file` (plus `script.json` with `--script`), and works on both Colab `clone` and local `kokoro`:

1. **Structured Block Script (`=== s001 | pause after: 800 ms ===`):**  
   Auto-detected when `=== ... ===` headers are present. Skips any `SETTINGS` preamble, reads `EMOTION:`, `INSTRUCT:`, multi-line `TEXT:`, and uses each block's exact `pause after` timing.
   ```cmd
   run.bat --file "script_blocks.txt" --output "narration.wav" --lines-json "lines.json"
   ```
2. **Tagged Script (`[emotion]` tags + `[pause 0.8]` / `[beat]`):**  
   Extracts leading `[tag]` per paragraph as `instruct` for Colab (and strips it cleanly for Kokoro so tags are never spoken aloud). Standalone `[pause 0.8]` or `[beat]` (`0.6s`) lines set custom pauses between paragraphs.
   ```cmd
   run.bat --file "tagged_script.txt" --output "narration.wav" --lines-json "lines.json"
   ```
3. **Normal Plain Script (plain `.txt` or `--text "..."`):**  
   Synthesizes paragraph-by-paragraph (`--split paragraph` default, up to 350 chars) for natural flow, using `--gap` (`0.12s` / `0.10s`) inside long split paragraphs and `--para-gap` (`0.45s`) between paragraphs. Pass `--split sentence` for line-by-line or `--no-split` for one block.
   ```cmd
   run.bat --file "plain_script.txt" --output "narration.wav" --lines-json "lines.json"
   ```
4. **`script.json` (`--script`):**  
   Reads `lines` (`text`, `emotion`/`instruct`, `gap`) and optional top-level `voice`, and auto-writes `lines.json`.

#### Built-in Voices (Local CPU — No Colab Needed)
```cmd
run.bat --engine kokoro --voice am_michael --file "script.txt" --output "narration.wav"
run.bat --list-voices
```

---

## Single-Line Fixes, Pronunciation & Resume (Per-Line Chunk Cache)
Every cloned line is cached in `<output_dir>\.tts_cache\<output_stem>\` keyed by SHA-256 of `(text, instruct, voice)`.
- **Fix a word, line, or pronunciation:**
  1. Edit only that line/block in your script file (for pronunciation fixes: space out acronyms like `V C T`, spell years/numbers like `twenty twenty-seven`, or write names phonetically like `Kenzera` / `Rite to Ace`).
  2. Re-run the exact same `run.bat` command with the same `--output` and `--lines-json`.
  3. Unchanged lines load from disk in `0s`; only the edited line is sent to Colab (~15–30s), and `narration.wav` + `lines.json` are re-stitched with updated timestamps.
- **Re-roll the same line without changing words:** Tweak `INSTRUCT:` / `[emotion]` slightly (or add/remove a comma), or delete that line's `<hash>.wav` from `.tts_cache\<output_stem>\` and re-run.
- **Resume after disconnect:** Re-running automatically skips all already-cached lines.
- **Override/disable:** Use `--cache-dir <path>` or `--no-cache`.

---

## Optional Post-Processing Audio Cleaner (`clean.bat` / `--clean`)
Keep your raw TTS output untouched by default, and run post-processing only when you want extra noise removal, vocal clarity, `-16 LUFS` loudness, and pause/breath cleanup:

- **Standalone (on any existing WAV + `lines.json`):**
  ```cmd
  clean.bat "narration.wav" --lines-json "lines.json" --preset natural
  ```
  Saves `narration_clean.wav` and `lines_clean.json` with remapped timestamps (non-destructive; pass `--in-place` to overwrite).
- **Directly after generation:**
  ```cmd
  run.bat --file "script.txt" --output "narration.wav" --lines-json "lines.json" --clean
  ```
- **Presets & Options:**
  - `--denoise ai`: runs **DeepFilterNet3** neural speech enhancement (removes room hiss/buzz cleanly without metallic DSP artifacts).
  - `--preset natural` (default): `ffmpeg` highpass (80 Hz) + subtle presence EQ + `-16 LUFS` `loudnorm` + caps pauses `> 0.65s` + softens noise/breaths in silences.
  - `--preset tight`: tighter pauses (`0.35s` max, trims short pauses) for Shorts/Reels.
  - `--preset broadcast`: light `afftdn` + presence EQ (`+2.5 dB`).
  - `--preserve-length`: noise-gates breaths/silences without changing audio length or `lines.json` timestamps.

---

## CLI Options

| Option | Description | Default |
|---|---|---|
| `--text "..."` | Direct text string to speak | None |
| `--file "path.txt"` | Read `.txt` or `=== s001 ===` block script | None |
| `--script "script.json"` | Read `script.json` (`lines`, optional `voice`) | None |
| `--output "out.wav"` | Output WAV path | `output.wav` |
| `--lines-json "lines.json"` | Save sentence/block timestamps JSON | Auto for `--script` |
| `--engine clone\|kokoro` | Force engine (auto-detected from `--voice`) | `clone` |
| `--voice <id>` | `my_voice` (Colab) or `am_michael`, `af_heart`, etc. | `my_voice` |
| `--split paragraph\|sentence\|none` | Chunking mode for `--text` / `--file` | `paragraph` |
| `--gap 0.12` | Intra-paragraph pause (seconds) | `0.12` |
| `--para-gap 0.45` | Inter-paragraph pause (seconds) | `0.45` |
| `--speed 1.0` | Speed multiplier (Kokoro only) | `1.0` |
| `--server-url <url>` | Override Colab URL (`HYBRID_TTS_URL` / `.colab_url`) | `.colab_url` |
| `--cache-dir <dir>` | Custom per-line chunk cache directory | `<out>/.tts_cache/<stem>` |
| `--no-cache` | Disable per-line chunk caching | `False` |
