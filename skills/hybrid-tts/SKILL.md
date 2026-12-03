---
name: hybrid-tts
description: >-
  Generate studio-quality voiceover audio using Hybrid TTS: local Kokoro-82M on CPU for instant
  built-in voices, or remote Google Colab CUDA GPU (Qwen3-TTS 1.7B) for cloned voice narration.
  Supports structured === s001 | pause after: X ms === blocks, paragraph-flow chunking,
  [emotion] tags, [pause X] markers, per-line disk caching, and lines.json timestamps.
---

# Hybrid TTS Skill (Local Kokoro CPU + Colab CUDA Voice Clone)

This skill routes voiceover synthesis to the fastest engine for the job:
1. **Cloned Voice (`--engine clone` / `--voice my_voice`)**: Sends lines one-by-one to your Google Colab CUDA GPU (`colab_server.py` over `localtunnel`), caches every line locally, and stitches a studio-normalized 24 kHz WAV + `lines.json`.
2. **Built-in Studio Voices (`--engine kokoro` / `--voice am_michael`, `af_heart`, etc.)**: Runs locally on Windows CPU in seconds using `kokoro-onnx`.

---

## 1. Colab Server Setup (For Cloned Voice)
1. Open `colab_tts.ipynb` in Google Colab (**T4 GPU** runtime).
2. Upload `colab_server.py` and your `voice_sample.m4a`.
3. Copy the printed `https://....loca.lt` URL and save it locally:
   ```cmd
   D:\code\shorts\hybrid_tts\set_colab_url.bat https://<your-tunnel>.loca.lt
   ```

---

## 2. Generating Audio

### A. Structured Block Script (from `script-to-qwen-tts`)
`generate.py` auto-detects `=== s001 | pause after: 800 ms ===` blocks (`EMOTION:`, `INSTRUCT:`, `TEXT:`):
```cmd
D:\code\shorts\hybrid_tts\run.bat --file "script_blocks.txt" --output "narration.wav" --lines-json "lines.json"
```

### B. Standard `.txt` Script (Paragraph Flow)
```cmd
D:\code\shorts\hybrid_tts\run.bat --file "script.txt" --output "narration.wav" --lines-json "lines.json"
```
* Keeps multi-sentence paragraphs together (`--split paragraph` default, up to 350 chars).
* Supports `[emotion]` tags at the start of paragraphs and standalone `[pause 0.8]` / `[beat]` lines.

### C. Local Kokoro CPU (No Colab Needed)
```cmd
D:\code\shorts\hybrid_tts\run.bat --engine kokoro --voice am_michael --file "script.txt" --output "narration.wav" --lines-json "lines.json"
```

---

## 3. Single-Line Fixes & Resume (Per-Line Cache)
Every cloned line is cached in `<output_dir>\.tts_cache\<output_stem>\` by content hash `(text, instruct, voice)`.
* Edit a line or `pause after` in your script and re-run the same command: unchanged lines load in `0s`, only the edited block hits Colab, and `lines.json` timestamps update automatically.
* If Colab disconnects mid-run, re-running resumes from the first uncached line.
* Pass `--no-cache` to bypass the cache or `--cache-dir <path>` to customize it.

---

## 4. Optional Post-Processing Audio Cleaner
To remove background room hiss, boost vocal clarity, normalize to `-16 LUFS`, and trim long pauses (while remapping `lines.json` timestamps):
```cmd
D:\code\shorts\hybrid_tts\clean.bat "narration.wav" --lines-json "lines.json" --preset natural --denoise ai
```
*(Add `--denoise ai` for DeepFilterNet3 neural speech enhancement, `--preserve-length` to keep timestamps unchanged, or pass `--clean --denoise ai` directly to `run.bat`.)*
