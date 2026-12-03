#!/usr/bin/env python3
"""Render segments.json with Qwen3-TTS, cache per segment, stitch to one WAV + SRT.

Usage:
  python synthesize.py segments.json --out out
  python synthesize.py segments.json --out out --only s001,s008 --takes 3
  python synthesize.py segments.json --out out --mock        # no GPU/model, test the pipeline

APIs used (verified against QwenLM/Qwen3-TTS qwen_tts/inference/qwen3_tts_model.py):
  generate_custom_voice(text, language, speaker, instruct, **gen)
  generate_voice_design(text, language, instruct, **gen)
  create_voice_clone_prompt(ref_audio, ref_text, x_vector_only_mode)
  generate_voice_clone(text, language, voice_clone_prompt, **gen)   # no instruct parameter
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

MODEL_IDS = {
    "custom": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
    "design": "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
    "clone": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
}
MOCK_SR = 24000


def seg_text(s):
    return (s.get("tts_text") or s.get("text") or "").strip()


def full_instruct(meta, s):
    return " ".join(x for x in [meta.get("base_instruct", ""), s.get("instruct", "")] if x).strip()


def cache_key(meta, s, take, seed):
    mode = meta["mode"]
    payload = {
        "mode": mode,
        "text": seg_text(s),
        "lang": meta.get("language", "Auto"),
        "seed": seed,
        "take": take,
        "gen": meta.get("gen", {}),
    }
    if mode in {"custom", "design"}:
        payload["instruct"] = full_instruct(meta, s)
    if mode == "custom":
        payload["speaker"] = meta.get("speaker")
    if mode == "clone":
        v = s.get("voice") or meta.get("default_voice")
        payload["voice"] = v
        payload["bank"] = (meta.get("voice_bank") or {}).get(v)
    return hashlib.sha1(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]


def trim_silence(wav, sr, thresh_db=-45.0, keep_ms=25):
    """Trim leading/trailing near-silence so pause_after_ms fully controls gaps."""
    wav = np.asarray(wav, dtype=np.float32)
    if wav.size == 0:
        return wav
    win = max(1, int(sr * 0.01))
    n = wav.size // win
    if n == 0:
        return wav
    rms = np.sqrt(np.mean(wav[: n * win].reshape(n, win) ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(rms + 1e-12)
    voiced = np.where(db > thresh_db)[0]
    if voiced.size == 0:
        return wav
    keep = int(sr * keep_ms / 1000)
    start = max(0, voiced[0] * win - keep)
    end = min(wav.size, (voiced[-1] + 1) * win + keep)
    return wav[start:end]


def fade(wav, sr, ms=8):
    n = min(int(sr * ms / 1000), wav.size // 2)
    if n > 0:
        ramp = np.linspace(0, 1, n, dtype=np.float32)
        wav = wav.copy()
        wav[:n] *= ramp
        wav[-n:] *= ramp[::-1]
    return wav


def srt_time(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


class Engine:
    def __init__(self, meta, device, dtype, flash, mock):
        self.meta, self.mock = meta, mock
        self.mode = meta["mode"]
        self.prompts = {}
        if mock:
            return
        import torch
        from qwen_tts import Qwen3TTSModel

        self.torch = torch
        kw = dict(device_map=device, dtype=getattr(torch, dtype))
        if flash:
            kw["attn_implementation"] = "flash_attention_2"
        self.model = Qwen3TTSModel.from_pretrained(MODEL_IDS[self.mode], **kw)
        if self.mode == "clone":
            bank = meta.get("voice_bank") or {}
            if not bank and meta.get("ref_audio"):
                bank = {"default": {"ref_audio": meta["ref_audio"], "ref_text": meta.get("ref_text")}}
            for name, v in bank.items():
                self.prompts[name] = self.model.create_voice_clone_prompt(
                    ref_audio=v["ref_audio"],
                    ref_text=v.get("ref_text"),
                    x_vector_only_mode=not v.get("ref_text"),
                )

    def generate(self, s, seed):
        meta, text = self.meta, seg_text(s)
        lang = meta.get("language", "Auto")
        if self.mock:
            words = max(1, len(text.split()))
            t = np.arange(int(MOCK_SR * 0.35 * words)) / MOCK_SR
            freq = 180 + 40 * (s.get("intensity", 3))
            return (0.2 * np.sin(2 * np.pi * freq * t)).astype(np.float32), MOCK_SR

        self.torch.manual_seed(seed)
        gen = dict(meta.get("gen", {}))
        if self.mode == "custom":
            wavs, sr = self.model.generate_custom_voice(
                text=text, language=lang, speaker=meta["speaker"],
                instruct=full_instruct(meta, s) or None, **gen)
        elif self.mode == "design":
            wavs, sr = self.model.generate_voice_design(
                text=text, language=lang, instruct=full_instruct(meta, s), **gen)
        else:
            v = s.get("voice") or meta.get("default_voice") or "default"
            wavs, sr = self.model.generate_voice_clone(
                text=text, language=lang, voice_clone_prompt=self.prompts[v], **gen)
        return np.asarray(wavs[0], dtype=np.float32), sr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("segments")
    ap.add_argument("--out", default="out")
    ap.add_argument("--only", help="comma-separated segment ids to (re)render; others use cache if present")
    ap.add_argument("--takes", type=int, default=1, help="takes to generate per segment (for audition)")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--device", default="cuda:0")
    ap.add_argument("--dtype", default="bfloat16", choices=["bfloat16", "float16", "float32"])
    ap.add_argument("--no-flash", action="store_true")
    ap.add_argument("--force", action="store_true", help="ignore cache")
    ap.add_argument("--mock", action="store_true", help="write tones instead of calling the model")
    a = ap.parse_args()

    data = json.load(open(a.segments, encoding="utf-8"))
    meta, segs = data["meta"], data["segments"]
    base_seed = a.seed if a.seed is not None else meta.get("seed", 1234)
    only = set(a.only.split(",")) if a.only else None
    out = Path(a.out)
    seg_dir = out / "segments"
    seg_dir.mkdir(parents=True, exist_ok=True)

    engine = None  # lazy: avoid loading the model if everything is cached
    sr_final = None
    clips = []  # (segment, wav, sr)
    missing = []

    for idx, s in enumerate(segs):
        sid = s["id"]
        chosen = int(s.get("take", 1))
        wanted_takes = range(1, a.takes + 1) if (only is None or sid in only) else [chosen]
        for take in wanted_takes:
            seed = base_seed + idx * 100 + take
            path = seg_dir / f"{sid}.t{take}.{cache_key(meta, s, take, seed)}.wav"
            if path.exists() and not a.force:
                continue
            if only is not None and sid not in only:
                continue  # not selected and not cached: handled below
            if engine is None:
                engine = Engine(meta, a.device, a.dtype, not a.no_flash, a.mock)
            wav, sr = engine.generate(s, seed)
            sf.write(path, wav, sr)
            print(f"rendered {sid} take {take} ({len(wav) / sr:.1f}s)")

        # locate the chosen take's clip
        seed_c = base_seed + idx * 100 + chosen
        p = seg_dir / f"{sid}.t{chosen}.{cache_key(meta, s, chosen, seed_c)}.wav"
        if p.exists():
            wav, sr = sf.read(p, dtype="float32")
            clips.append((s, wav, sr))
        else:
            missing.append(sid)

    if only is not None and missing:
        print(f"note: {len(missing)} segments not rendered yet; final.wav skipped "
              f"(audition mode). Run again without --only to render everything.")
        return 0
    if missing:
        print("ERROR missing clips:", missing)
        return 1

    sr_final = clips[0][2]
    pieces, timeline, t = [], [], 0.0
    for s, wav, sr in clips:
        if sr != sr_final:
            print(f"ERROR sample-rate mismatch in {s['id']}: {sr} vs {sr_final}")
            return 1
        w = fade(trim_silence(wav, sr), sr)
        dur = len(w) / sr
        pause = s.get("pause_after_ms", meta.get("default_pause_ms", 350)) / 1000
        timeline.append({"id": s["id"], "start": round(t, 3), "end": round(t + dur, 3),
                         "emotion": s.get("emotion"), "text": s.get("text") or seg_text(s)})
        pieces += [w, np.zeros(int(sr * pause), dtype=np.float32)]
        t += dur + pause

    final = np.concatenate(pieces)
    peak = float(np.max(np.abs(final))) or 1.0
    final = final * (10 ** (-1.0 / 20) / peak)  # peak-normalize to -1 dBFS
    sf.write(out / "final.wav", final, sr_final)
    json.dump(timeline, open(out / "timeline.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    with open(out / "subtitles.srt", "w", encoding="utf-8") as f:
        for n, e in enumerate(timeline, 1):
            f.write(f"{n}\n{srt_time(e['start'])} --> {srt_time(e['end'])}\n{e['text']}\n\n")
    print(f"wrote {out/'final.wav'} ({len(final)/sr_final:.1f}s), timeline.json, subtitles.srt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
