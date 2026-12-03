"""Remote Qwen3-TTS CUDA Server for Google Colab.

Runs Qwen3-TTS-12Hz-1.7B-Base on NVIDIA CUDA (fp16/bf16) and returns
studio-normalized 24kHz WAV (base64) + sentence timestamps (lines_meta)
over HTTP so the local Windows client can save them directly to disk.
"""

import base64
import gc
import io
import os
import re
import subprocess
import threading
import time
import warnings
from pathlib import Path
from typing import List, Optional, Union

import numpy as np
import soundfile as sf
import torch
import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

warnings.filterwarnings("ignore")
os.environ["SOX_VERBOSITY"] = "0"
os.environ["PYTHONWARNINGS"] = "ignore"

PORT = int(os.environ.get("PORT", "8765"))
MODEL_ID = os.environ.get("QWEN_TTS_MODEL", "Qwen/Qwen3-TTS-12Hz-1.7B-Base")
DEFAULT_VOICE_SAMPLE = Path(os.environ.get("VOICE_SAMPLE_PATH", "/content/voice_sample.m4a"))
DEFAULT_REF_TEXT = os.environ.get(
    "VOICE_REF_TEXT",
    "Hey everyone, welcome back. Today we are taking a closer look at something most people scroll right past. "
    "Even though it affects almost every match you play. Take a second to think about it, "
    "because once you notice the pattern, it's really hard to unsee. Let's break it down."
)

app = FastAPI(title="Hybrid TTS - Colab CUDA Voice Clone Server")
_GENERATION_LOCK = threading.Lock()
_QWEN_MODEL = None
_VOICE_PROMPT = None
_DEVICE = "cpu"
_DTYPE_NAME = "float32"


def prepare_reference_audio(ref_path: Path) -> Path:
    """Convert non-WAV reference audio to 24kHz mono WAV for fast loading."""
    if ref_path.suffix.lower() == ".wav":
        return ref_path
    wav_cache = ref_path.with_suffix(".cached.wav")
    if not wav_cache.exists() or wav_cache.stat().st_mtime < ref_path.stat().st_mtime:
        try:
            subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-i", str(ref_path), "-ac", "1", "-ar", "24000", str(wav_cache)],
                check=True,
            )
            return wav_cache
        except Exception:
            return ref_path
    return wav_cache


def parse_line_instructions(raw_line: str, default_instruct: Optional[str] = None) -> tuple[str, Optional[str]]:
    """Extract leading [emotion] tag from a line."""
    clean = raw_line.strip()
    tag_match = re.match(r"^\[([a-zA-Z0-9\s,_\-'\"]+)\]\s*(.*)$", clean)
    if tag_match:
        return tag_match.group(2).strip(), tag_match.group(1).strip()
    return clean, default_instruct


def init_engine():
    global _QWEN_MODEL, _VOICE_PROMPT, _DEVICE, _DTYPE_NAME
    if _QWEN_MODEL is not None:
        return

    if torch.cuda.is_available():
        _DEVICE = "cuda:0"
        # Use bfloat16 on Ampere+ (SM 8.0+, e.g. L4/A100), float16 on Turing (T4)
        major, _ = torch.cuda.get_device_capability(0)
        if major >= 8 and torch.cuda.is_bf16_supported():
            dtype = torch.bfloat16
            _DTYPE_NAME = "bfloat16"
        else:
            dtype = torch.float16
            _DTYPE_NAME = "float16"
        dev_label = f"CUDA ({torch.cuda.get_device_name(0)}, {_DTYPE_NAME})"
    else:
        _DEVICE = "cpu"
        dtype = torch.float32
        _DTYPE_NAME = "float32"
        dev_label = "CPU (float32)"

    print(f"Loading {MODEL_ID} on {dev_label}...", flush=True)
    from qwen_tts import Qwen3TTSModel

    _QWEN_MODEL = Qwen3TTSModel.from_pretrained(
        MODEL_ID,
        device_map=_DEVICE,
        dtype=dtype,
    )

    if not DEFAULT_VOICE_SAMPLE.exists():
        raise RuntimeError(
            f"Reference voice sample not found at {DEFAULT_VOICE_SAMPLE}. "
            "Upload voice_sample.m4a (or set VOICE_SAMPLE_PATH)."
        )

    clean_ref = prepare_reference_audio(DEFAULT_VOICE_SAMPLE)
    print(f"Extracting vocal timbre from {clean_ref}...", flush=True)
    _VOICE_PROMPT = _QWEN_MODEL.create_voice_clone_prompt(
        ref_audio=str(clean_ref),
        ref_text=DEFAULT_REF_TEXT,
        x_vector_only_mode=False,
    )
    print(f"Colab Voice Clone Server READY on port {PORT}!", flush=True)


class CloneRequest(BaseModel):
    lines: List[Union[str, dict]]
    gap_seconds: float = 0.3
    lead_seconds: float = 0.35
    outro_seconds: float = 0.6
    default_instruct: Optional[str] = None
    voice: Optional[str] = "my_voice"


@app.on_event("startup")
async def startup_event():
    init_engine()


@app.get("/health")
def health():
    return {
        "status": "ready" if _QWEN_MODEL is not None else "loading",
        "device": _DEVICE,
        "dtype": _DTYPE_NAME,
        "model": MODEL_ID,
        "port": PORT,
    }


@app.post("/generate")
def generate(req: CloneRequest):
    if _QWEN_MODEL is None:
        raise HTTPException(status_code=503, detail="Model is still initializing.")

    with _GENERATION_LOCK:
        t_start = time.time()
        audio_chunks = []
        line_gaps = []
        final_texts = []
        sample_rate = 24000

        for idx, item in enumerate(req.lines, 1):
            if isinstance(item, dict):
                raw_text = str(item.get("text", "")).strip()
                instruct = item.get("emotion") or item.get("instruct") or req.default_instruct
                custom_gap = float(item.get("gap", req.gap_seconds))
                clean_text, final_instruct = parse_line_instructions(raw_text, instruct)
            else:
                custom_gap = req.gap_seconds
                clean_text, final_instruct = parse_line_instructions(str(item), req.default_instruct)

            if not clean_text:
                continue

            print(f"[{idx}/{len(req.lines)}] [{final_instruct or 'neutral'}] {clean_text[:60]}", flush=True)
            wavs, sr = _QWEN_MODEL.generate_voice_clone(
                text=clean_text,
                language="English",
                voice_clone_prompt=_VOICE_PROMPT,
                instruct=final_instruct,
            )

            sample_rate = sr
            audio = np.array(wavs[0], copy=True, dtype=np.float32)
            del wavs

            thr = 0.005 * np.abs(audio).max()
            idx_above = np.where(np.abs(audio) > thr)[0]
            if len(idx_above):
                a = max(0, idx_above[0] - int(0.02 * sr))
                b = min(len(audio), idx_above[-1] + int(0.05 * sr))
                audio = audio[a:b]

            audio_chunks.append(audio)
            line_gaps.append(custom_gap)
            final_texts.append(clean_text)

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        gc.collect()

        if not audio_chunks:
            raise HTTPException(status_code=400, detail="No audio was generated.")

        lead_silence = np.zeros(int(req.lead_seconds * sample_rate), dtype=np.float32)
        outro_silence = np.zeros(int(req.outro_seconds * sample_rate), dtype=np.float32)

        final_pieces = [lead_silence]
        current_time = req.lead_seconds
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
        if len(audio_chunks) > 1:
            full_audio = full_audio / (np.abs(full_audio).max() + 1e-9) * 0.95

        buf = io.BytesIO()
        sf.write(buf, full_audio, sample_rate, format="WAV")
        wav_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

        duration = len(full_audio) / sample_rate
        total_time = time.time() - t_start
        print(f"Done: {duration:.2f}s audio synthesized in {total_time:.1f}s", flush=True)

        return {
            "status": "ok",
            "voice": req.voice or "my_voice",
            "sample_rate": sample_rate,
            "duration": round(duration, 3),
            "total_time": round(total_time, 2),
            "lines": lines_meta,
            "wav_base64": wav_b64,
        }


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
