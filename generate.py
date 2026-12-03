"""Hybrid TTS CLI: Local Kokoro-82M (CPU) + Remote Qwen3-TTS (Colab CUDA GPU).

- Built-in voices (--engine kokoro / --voice am_michael, af_heart, etc.):
  Synthesizes locally on CPU in milliseconds.
- Cloned voice (--engine clone / --voice my_voice):
  Sends lines to the Google Colab CUDA server (via --server-url, HYBRID_TTS_URL,
  or .colab_url) and saves the returned 24kHz WAV + lines.json locally.
"""

import argparse
import base64
import hashlib
import http.client
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
os.environ["SOX_VERBOSITY"] = "0"
os.environ["PYTHONWARNINGS"] = "ignore"

import numpy as np
import soundfile as sf

BASE_DIR = Path(__file__).resolve().parent
COLAB_URL_FILE = BASE_DIR / ".colab_url"

POPULAR_KOKORO_VOICES = {
    "am_michael": "American Male - Deep, natural, conversational (Default Male)",
    "af_heart": "American Female - Warm, expressive, natural (Default Female)",
    "am_adam": "American Male - Warm, authoritative narrator",
    "am_echo": "American Male - Crisp, energetic, punchy",
    "am_eric": "American Male - Friendly, upbeat conversational",
    "am_fenrir": "American Male - Resonant, dramatic, cinematic",
    "am_liam": "American Male - Modern, youthful tone",
    "am_onyx": "American Male - Deep, smooth baritone",
    "am_puck": "American Male - Animated, expressive character",
    "af_bella": "American Female - Calm, steady, balanced",
    "af_sarah": "American Female - Professional, documentary / news",
    "af_nova": "American Female - Crisp, clear, engaging",
    "af_river": "American Female - Gentle, soothing, relaxed",
    "af_sky": "American Female - Youthful, bright",
    "bf_emma": "British Female - Articulate, polished narration",
    "bf_isabella": "British Female - Elegant, warm British",
    "bm_george": "British Male - Distinguished, BBC style",
    "bm_lewis": "British Male - Engaging, modern British",
}


def find_kokoro_files() -> tuple[Path, Path]:
    """Locate Kokoro ONNX model and voices binary across local, sibling, and home dirs."""
    candidates = [
        BASE_DIR / "kokoro",
        BASE_DIR.parent / "standalone_tts" / "kokoro",
        Path.home() / ".faceless-shorts" / "kokoro",
    ]
    for folder in candidates:
        model_path = folder / "kokoro-v1.0.onnx"
        voices_path = folder / "voices-v1.0.bin"
        if model_path.exists() and voices_path.exists():
            return model_path, voices_path
    raise FileNotFoundError(
        "Kokoro model/voices not found. Checked:\n" + "\n".join(f"  - {c}" for c in candidates)
    )


def parse_block_script(text: str, default_gap: float = 0.45) -> list[dict]:
    """Parse structured '=== s001 | pause after: 800 ms ===' blocks with EMOTION/INSTRUCT/TEXT."""
    header_re = re.compile(r"^===\s*(.*?)\s*===\s*$", re.MULTILINE)
    matches = list(header_re.finditer(text))
    if not matches:
        return []

    chunks: list[dict] = []
    for idx, m in enumerate(matches):
        header = m.group(1)
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        body = text[start:end].strip()

        gap_sec = default_gap
        pause_m = re.search(r"pause\s+after\s*:\s*([\d.]+)\s*(ms|s)?", header, re.IGNORECASE)
        if pause_m:
            val = float(pause_m.group(1))
            unit = (pause_m.group(2) or "ms").lower()
            gap_sec = val / 1000.0 if unit == "ms" else val

        emotion_val = None
        instruct_val = None
        text_lines: list[str] = []
        in_text = False

        for line in body.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if not in_text and re.match(r"^EMOTION\s*:", stripped, re.IGNORECASE):
                emotion_val = re.split(r":", stripped, maxsplit=1)[1].strip()
            elif not in_text and re.match(r"^INSTRUCT\s*:", stripped, re.IGNORECASE):
                instruct_val = re.split(r":", stripped, maxsplit=1)[1].strip()
            elif re.match(r"^TEXT\s*:", stripped, re.IGNORECASE):
                in_text = True
                first_part = re.split(r":", stripped, maxsplit=1)[1].strip()
                if first_part:
                    text_lines.append(first_part)
            elif in_text:
                text_lines.append(stripped)

        text_val = " ".join(text_lines).strip()
        if not text_val:
            continue

        effective_instruct = instruct_val or emotion_val
        chunks.append({
            "text": text_val,
            "emotion": effective_instruct,
            "instruct": effective_instruct,
            "emotion_label": emotion_val,
            "gap": gap_sec,
        })

    return chunks


def split_text_smart(
    text: str,
    mode: str = "paragraph",
    max_chars: int = 350,
    flow_gap: float = 0.10,
    para_gap: float = 0.45,
) -> list[dict]:
    """Split text into chunks with natural flow.

    - Auto-detects structured '=== s001 | pause after: 800 ms ===' block scripts.
    - 'paragraph': keeps multi-sentence thoughts together (up to max_chars) so TTS
      maintains natural prosody, using a short flow_gap within long paragraphs and
      para_gap between paragraphs. Supports standalone [pause 0.8] / [beat] lines.
    - 'sentence': splits every sentence with flow_gap.
    - 'none': single block.
    """
    if re.search(r"^===\s*[^=\n]+\s*===\s*$", text, re.MULTILINE):
        return parse_block_script(text, default_gap=para_gap)

    if mode == "none":
        return [{"text": text.strip(), "gap": para_gap}]

    paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
    chunks: list[dict] = []

    for p in paragraphs:
        # Standalone pause marker, e.g. [pause 0.8] or [beat]
        pause_match = re.match(r"^\[(?:pause\s+([\d.]+)|beat)\]$", p, re.IGNORECASE)
        if pause_match:
            extra = float(pause_match.group(1)) if pause_match.group(1) else 0.6
            if chunks:
                chunks[-1]["gap"] = extra
            continue

        tag_match = re.match(r"^\[([a-zA-Z0-9\s,_\-'\"]+)\]\s*(.*)$", p)
        tag = tag_match.group(1).strip() if tag_match else None
        content = tag_match.group(2).strip() if tag_match else p
        if not content:
            continue

        if mode == "paragraph" and len(content) <= max_chars:
            chunks.append({
                "text": content,
                "emotion": tag,
                "gap": para_gap,
            })
            continue

        # Split into sentences (protecting '...' ellipsis)
        safe_content = content.replace("...", "…")
        parts = [pt.replace("…", "...").strip() for pt in re.split(r"(?<=[.?!])\s+", safe_content) if pt.strip()]

        if mode == "sentence":
            for idx, part in enumerate(parts):
                chunks.append({
                    "text": part,
                    "emotion": tag,
                    "gap": para_gap if idx == len(parts) - 1 else flow_gap,
                })
        else:
            # Group sentences up to max_chars so long paragraphs still flow naturally
            grouped: list[str] = []
            buf = ""
            for part in parts:
                if buf and len(buf) + 1 + len(part) > max_chars:
                    grouped.append(buf)
                    buf = part
                else:
                    buf = f"{buf} {part}".strip() if buf else part
            if buf:
                grouped.append(buf)

            for idx, grp in enumerate(grouped):
                chunks.append({
                    "text": grp,
                    "emotion": tag,
                    "gap": para_gap if idx == len(grouped) - 1 else flow_gap,
                })

    return chunks


def strip_all_emotion_tags(text: str) -> str:
    return re.sub(r"\[[a-zA-Z0-9\s,_\-'\"]+\]\s*", "", text).strip()


def generate_local_kokoro(
    lines: list,
    output_path: Path,
    voice: str,
    speed: float,
    gap_seconds: float,
    lead_seconds: float = 0.35,
    outro_seconds: float = 0.6,
    lines_json_path: Path | None = None,
):
    """Synthesize lines locally using Kokoro-82M ONNX on CPU."""
    os.environ["ONNX_PROVIDER"] = "CPUExecutionProvider"
    from kokoro_onnx import Kokoro

    model_path, voices_path = find_kokoro_files()
    kokoro = Kokoro(str(model_path), str(voices_path))
    available = set(kokoro.get_voices())
    if voice not in available:
        print(f"Warning: Voice '{voice}' not found in Kokoro. Falling back to 'am_michael'.")
        voice = "am_michael"

    audio_chunks = []
    line_gaps = []
    final_texts = []
    sample_rate = 24000
    t_start = time.time()

    print(f"Synthesizing {len(lines)} line(s) locally with Kokoro-82M [Voice: {voice}, Speed: {speed}]:", flush=True)
    for idx, item in enumerate(lines, 1):
        if isinstance(item, dict):
            raw_text = str(item.get("text", ""))
            custom_gap = float(item.get("gap", gap_seconds))
        else:
            raw_text = str(item)
            custom_gap = gap_seconds

        clean_text = strip_all_emotion_tags(raw_text)
        if not clean_text:
            continue

        display = clean_text if len(clean_text) <= 50 else clean_text[:47] + "..."
        print(f"  [{idx}/{len(lines)}] \"{display}\" ...", end="", flush=True)
        t0 = time.time()
        samples, sr = kokoro.create(clean_text, voice=voice, speed=speed, lang="en-us")
        print(f" done ({time.time() - t0:.2f}s)", flush=True)

        sample_rate = sr
        audio = samples
        thr = 0.005 * np.abs(audio).max()
        idx_above = np.where(np.abs(audio) > thr)[0]
        if len(idx_above):
            a = max(0, idx_above[0] - int(0.04 * sr))
            b = min(len(audio), idx_above[-1] + int(0.12 * sr))
            audio = audio[a:b]

        audio_chunks.append(audio)
        line_gaps.append(custom_gap)
        final_texts.append(clean_text)

    if not audio_chunks:
        raise SystemExit("Error: No audio was generated.")

    lead_silence = np.zeros(int(lead_seconds * sample_rate), dtype=np.float32)
    outro_silence = np.zeros(int(outro_seconds * sample_rate), dtype=np.float32)
    final_pieces = [lead_silence]
    current_time = lead_seconds
    lines_meta = []

    for i, chunk in enumerate(audio_chunks):
        line_start = current_time
        line_dur = len(chunk) / sample_rate
        line_end = line_start + line_dur
        lines_meta.append({
            "i": i,
            "text": final_texts[i],
            "start": round(line_start, 3),
            "end": round(line_end, 3),
        })
        final_pieces.append(chunk)
        current_time = line_end
        if i < len(audio_chunks) - 1:
            pause_len = line_gaps[i]
            final_pieces.append(np.zeros(int(pause_len * sample_rate), dtype=np.float32))
            current_time += pause_len

    final_pieces.append(outro_silence)
    full_audio = np.concatenate(final_pieces)
    full_audio = full_audio / (np.abs(full_audio).max() + 1e-9) * 0.95

    output_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(output_path), full_audio, sample_rate)
    duration = len(full_audio) / sample_rate

    if lines_json_path:
        lines_json_path.parent.mkdir(parents=True, exist_ok=True)
        lines_json_path.write_text(
            json.dumps({"duration": round(duration, 3), "voice": voice, "lines": lines_meta}, indent=1),
            encoding="utf-8",
        )
        print(f"Lines metadata saved to: {lines_json_path}")

    print(f"\nSUCCESS (Local Kokoro CPU)! Audio saved to: {output_path}")
    print(f"Duration: {duration:.2f}s | Synthesis Time: {time.time() - t_start:.2f}s")


def resolve_colab_url(cli_url: str | None) -> str:
    """Resolve Colab server URL from CLI flag, HYBRID_TTS_URL env var, or .colab_url file."""
    url = cli_url or os.environ.get("HYBRID_TTS_URL")
    if not url and COLAB_URL_FILE.exists():
        url = COLAB_URL_FILE.read_text(encoding="utf-8").strip()
    if not url:
        raise SystemExit(
            "Colab server URL not configured.\n"
            "Start colab_tts.ipynb on Google Colab, then run:\n"
            "  set_colab_url.bat https://<your-tunnel>.trycloudflare.com\n"
            "or pass --server-url https://<your-tunnel>.trycloudflare.com"
        )
    return url.rstrip("/")


def _line_cache_key(item, default_instruct: str | None, voice: str) -> str:
    """Stable content hash for a line's text, emotion/instruct, and voice."""
    if isinstance(item, dict):
        text_val = str(item.get("text", "")).strip()
        instruct_val = item.get("emotion") or item.get("instruct") or default_instruct or ""
    else:
        text_val = str(item).strip()
        instruct_val = default_instruct or ""
    payload = json.dumps({"text": text_val, "instruct": instruct_val, "voice": voice}, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def generate_remote_colab(
    server_url: str | None,
    lines: list,
    output_path: Path,
    voice: str,
    gap_seconds: float,
    default_instruct: str | None,
    lines_json_path: Path | None,
    cache_dir: Path | None = None,
    lead_seconds: float = 0.35,
    outro_seconds: float = 0.6,
):
    """Synthesize lines on Colab CUDA with per-line disk caching and local stitching."""
    if cache_dir:
        cache_dir.mkdir(parents=True, exist_ok=True)

    # Check how many lines need remote synthesis
    keys = [_line_cache_key(item, default_instruct, voice) for item in lines]
    misses = [
        i for i, k in enumerate(keys)
        if not (cache_dir and (cache_dir / f"{k}.wav").exists() and (cache_dir / f"{k}.json").exists())
    ]

    if misses:
        if not server_url:
            raise SystemExit(
                f"{len(misses)} line(s) not in cache and Colab server URL is not configured.\n"
                "Start colab_tts.ipynb on Google Colab, then run:\n"
                "  set_colab_url.bat https://<your-tunnel>.loca.lt"
            )
        health_req = urllib.request.Request(
            f"{server_url}/health",
            headers={"User-Agent": "HybridTTSClient", "bypass-tunnel-reminder": "true"},
        )
        last_err = None
        for attempt in range(3):
            try:
                with urllib.request.urlopen(health_req, timeout=15) as resp:
                    health = json.loads(resp.read().decode("utf-8"))
                    if health.get("status") != "ready":
                        raise SystemExit(f"Colab server is not ready yet: {health}")
                    print(f"[COLAB CUDA] Connected ({health.get('device')}, {health.get('dtype')})", flush=True)
                    last_err = None
                    break
            except (urllib.error.URLError, http.client.HTTPException, TimeoutError) as e:
                last_err = e
                if attempt < 2:
                    time.sleep(2)
        if last_err is not None:
            raise SystemExit(f"Could not reach Colab server at {server_url}: {last_err}")
    else:
        print(f"[CACHE] All {len(lines)} line(s) loaded from {cache_dir} (0s)", flush=True)

    cached_count = len(lines) - len(misses)
    if misses:
        print(
            f"Processing {len(lines)} line(s) ({cached_count} cached, {len(misses)} to synthesize on Colab GPU)...",
            flush=True,
        )

    audio_chunks = []
    line_gaps = []
    final_texts = []
    sample_rate = 24000
    total_server_time = 0.0

    for idx, (item, key) in enumerate(zip(lines, keys), 1):
        custom_gap = float(item.get("gap", gap_seconds)) if isinstance(item, dict) else gap_seconds
        wav_cache = (cache_dir / f"{key}.wav") if cache_dir else None
        meta_cache = (cache_dir / f"{key}.json") if cache_dir else None

        if wav_cache and meta_cache and wav_cache.exists() and meta_cache.exists():
            chunk, sr = sf.read(str(wav_cache), dtype="float32")
            meta_info = json.loads(meta_cache.read_text(encoding="utf-8"))
            sample_rate = sr
            audio_chunks.append(chunk)
            line_gaps.append(custom_gap)
            final_texts.append(meta_info["text"])
            continue

        payload = json.dumps({
            "lines": [item],
            "gap_seconds": gap_seconds,
            "lead_seconds": 0.0,
            "outro_seconds": 0.0,
            "default_instruct": default_instruct,
            "voice": voice,
        }).encode("utf-8")

        data = None
        batch_err = None
        for attempt in range(3):
            post_req = urllib.request.Request(
                f"{server_url}/generate",
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "User-Agent": "HybridTTSClient",
                    "bypass-tunnel-reminder": "true",
                },
            )
            try:
                t0 = time.time()
                with urllib.request.urlopen(post_req, timeout=300) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                dt = time.time() - t0
                total_server_time += float(data.get("total_time", dt))
                print(f"  [Line {idx}/{len(lines)}] -> {data.get('duration')}s audio in {dt:.1f}s", flush=True)
                batch_err = None
                break
            except (urllib.error.URLError, http.client.HTTPException, TimeoutError) as e:
                batch_err = e
                if attempt < 2:
                    print(f"  [Line {idx}/{len(lines)}] Retry ({e})...", flush=True)
                    time.sleep(2)
        if batch_err is not None or data is None:
            raise SystemExit(f"Line {idx}/{len(lines)} failed: {batch_err}")

        wav_bytes = base64.b64decode(data["wav_base64"])
        chunk, sr = sf.read(io.BytesIO(wav_bytes), dtype="float32")
        sample_rate = sr
        clean_text = data["lines"][0]["text"] if data.get("lines") else str(item)

        if wav_cache and meta_cache:
            sf.write(str(wav_cache), chunk, sample_rate)
            meta_cache.write_text(json.dumps({"text": clean_text}, ensure_ascii=False), encoding="utf-8")

        audio_chunks.append(chunk)
        line_gaps.append(custom_gap)
        final_texts.append(clean_text)

    if not audio_chunks:
        raise SystemExit("Error: No audio was generated.")

    lead_silence = np.zeros(int(lead_seconds * sample_rate), dtype=np.float32)
    outro_silence = np.zeros(int(outro_seconds * sample_rate), dtype=np.float32)
    final_pieces = [lead_silence]
    current_time = lead_seconds
    all_lines_meta = []

    for i, chunk in enumerate(audio_chunks):
        line_start = current_time
        line_dur = len(chunk) / sample_rate
        line_end = line_start + line_dur
        all_lines_meta.append({
            "i": i,
            "text": final_texts[i],
            "start": round(line_start, 3),
            "end": round(line_end, 3),
        })
        final_pieces.append(chunk)
        current_time = line_end
        if i < len(audio_chunks) - 1:
            pause_len = line_gaps[i]
            final_pieces.append(np.zeros(int(pause_len * sample_rate), dtype=np.float32))
            current_time += pause_len

    final_pieces.append(outro_silence)
    full_audio = np.concatenate(final_pieces)
    full_audio = full_audio / (np.abs(full_audio).max() + 1e-9) * 0.95
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(output_path), full_audio, sample_rate)
    duration = len(full_audio) / sample_rate

    if lines_json_path:
        lines_json_path.parent.mkdir(parents=True, exist_ok=True)
        lines_json_path.write_text(
            json.dumps(
                {
                    "duration": round(duration, 3),
                    "voice": voice,
                    "lines": all_lines_meta,
                },
                indent=1,
            ),
            encoding="utf-8",
        )
        print(f"Lines metadata saved to: {lines_json_path}")

    print(f"\nSUCCESS (Colab CUDA)! Audio saved to: {output_path}")
    print(f"Duration: {duration:.2f}s | Server Time: {total_server_time:.2f}s | Lines: {len(all_lines_meta)}")


def print_available_voices():
    print("\n=== HYBRID TTS VOICES ===")
    print("1. Cloned Voice (Remote Colab CUDA GPU):")
    print("   --engine clone --voice my_voice\n")
    print("2. Built-in Studio Voices (Local Kokoro-82M CPU):")
    for vid, desc in POPULAR_KOKORO_VOICES.items():
        print(f"   {vid:<14} | {desc}")
    print()


def main():
    parser = argparse.ArgumentParser(description="Hybrid TTS: Local Kokoro CPU + Remote Colab Qwen3-TTS GPU")
    parser.add_argument("--text", help="Direct text string to speak")
    parser.add_argument("--file", help="Path to a text file")
    parser.add_argument("--script", help="Path to script.json")
    parser.add_argument("--output", default="output.wav", help="Output WAV path (default: output.wav)")
    parser.add_argument("--engine", choices=["clone", "kokoro"], help="Force 'clone' (Colab GPU) or 'kokoro' (Local CPU)")
    parser.add_argument("--voice", help="Voice ID (e.g. 'my_voice', 'am_michael', 'af_heart')")
    parser.add_argument("--speed", type=float, default=1.0, help="Speech speed multiplier (Kokoro only)")
    parser.add_argument("--gap", type=float, default=0.12, help="Pause between intra-paragraph chunks in seconds (default: 0.12)")
    parser.add_argument("--para-gap", type=float, default=0.45, help="Pause between paragraphs in seconds (default: 0.45)")
    parser.add_argument("--emotion", "--instruct", dest="emotion", help="Global emotional tone (clone only)")
    parser.add_argument("--lines-json", help="Path to write lines.json metadata")
    parser.add_argument("--split", choices=["paragraph", "sentence", "none"], default="paragraph", help="Chunking mode (default: paragraph)")
    parser.add_argument("--no-split", action="store_true", help="Alias for --split none")
    parser.add_argument("--server-url", help="Override Colab server URL (or set HYBRID_TTS_URL / .colab_url)")
    parser.add_argument("--cache-dir", help="Per-line chunk cache directory (default: <output_dir>/.tts_cache/<output_stem>)")
    parser.add_argument("--no-cache", action="store_true", help="Disable per-line chunk caching")
    parser.add_argument("--clean", action="store_true", help="Run post-process audio cleanup (saves <output>_clean.wav)")
    parser.add_argument("--clean-preset", choices=["natural", "tight", "broadcast"], default="natural", help="Post-process preset (default: natural)")
    parser.add_argument("--denoise", choices=["none", "light", "ai"], help="Denoise mode for --clean ('ai' = DeepFilterNet3)")
    parser.add_argument("--preserve-length", action="store_true", help="Gate noise/breaths without changing timestamps when --clean is set")
    parser.add_argument("--list-voices", action="store_true", help="List available voices and exit")

    args = parser.parse_args()
    if args.list_voices:
        print_available_voices()
        return

    split_mode = "none" if args.no_split else args.split
    script_voice = None
    if args.text:
        lines = split_text_smart(args.text, mode=split_mode, flow_gap=args.gap, para_gap=args.para_gap)
    elif args.file:
        content = Path(args.file).read_text(encoding="utf-8")
        lines = split_text_smart(content, mode=split_mode, flow_gap=args.gap, para_gap=args.para_gap)
    elif args.script:
        data = json.loads(Path(args.script).read_text(encoding="utf-8"))
        lines = data.get("lines", [])
        script_voice = data.get("voice")
    else:
        parser.print_help()
        sys.exit(1)

    voice = args.voice or script_voice
    engine = args.engine
    if not engine:
        if voice and (voice in POPULAR_KOKORO_VOICES or re.match(r"^[a-z]{2}_", voice)):
            engine = "kokoro"
        else:
            engine = "clone"

    if engine == "kokoro":
        voice = "am_michael" if (not voice or voice == "my_voice") else voice
    else:
        voice = voice or "my_voice"

    output_path = Path(args.output)
    lines_json_out = (
        Path(args.lines_json)
        if args.lines_json
        else (output_path.parent / "lines.json" if args.script else None)
    )

    if engine == "kokoro":
        generate_local_kokoro(
            lines=lines,
            output_path=output_path,
            voice=voice,
            speed=args.speed,
            gap_seconds=args.gap,
            lines_json_path=lines_json_out,
        )
    else:
        cache_dir = None if args.no_cache else (
            Path(args.cache_dir) if args.cache_dir else output_path.parent / ".tts_cache" / output_path.stem
        )
        try:
            server_url = resolve_colab_url(args.server_url)
        except SystemExit:
            server_url = None
        generate_remote_colab(
            server_url=server_url,
            lines=lines,
            output_path=output_path,
            voice=voice,
            gap_seconds=args.gap,
            default_instruct=args.emotion,
            lines_json_path=lines_json_out,
            cache_dir=cache_dir,
        )

    if args.clean:
        from clean_audio import clean_file
        clean_file(
            input_wav=output_path,
            lines_json_in=lines_json_out,
            preset=args.clean_preset,
            preserve_length=args.preserve_length,
            denoise=args.denoise,
        )


if __name__ == "__main__":
    main()
