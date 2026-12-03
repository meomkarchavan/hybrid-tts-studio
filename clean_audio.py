"""Post-processing audio cleaner for Hybrid TTS outputs.

Applies studio DSP via ffmpeg (highpass, adaptive denoise, declick, presence EQ,
gentle compression, -16 LUFS loudnorm) plus smart pause/breath cleanup with
automatic lines.json timestamp remapping (or --preserve-length mode).
"""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

PRESETS = {
    "natural": {
        "denoise_nf": -22,
        "anlmdn_s": 0.002,
        "eq_presence_db": 2.5,
        "max_pause": 0.65,
        "short_pause_min": None,
        "short_pause_target": None,
        "silence_db": -42.0,
        "gate_attenuation": 0.10,
    },
    "tight": {
        "denoise_nf": -22,
        "anlmdn_s": 0.002,
        "eq_presence_db": 3.0,
        "max_pause": 0.35,
        "short_pause_min": 0.20,
        "short_pause_target": 0.12,
        "silence_db": -40.0,
        "gate_attenuation": 0.08,
    },
    "broadcast": {
        "denoise_nf": -18,
        "anlmdn_s": 0.004,
        "eq_presence_db": 3.2,
        "max_pause": 0.55,
        "short_pause_min": None,
        "short_pause_target": None,
        "silence_db": -44.0,
        "gate_attenuation": 0.05,
    },
}


def run_ffmpeg_dsp(
    input_wav: Path,
    output_wav: Path,
    denoise_nf: int = -22,
    anlmdn_s: float = 0.002,
    eq_presence_db: float = 2.5,
    sample_rate: int = 24000,
) -> None:
    """Run studio DSP chain via ffmpeg: hum cut, NLM+FFT denoise, declick, EQ, comp, -16 LUFS."""
    af_chain = ",".join([
        "highpass=f=100",
        "equalizer=f=150:t=q:w=6:g=-4",
        f"anlmdn=s={anlmdn_s}:p=0.002:r=0.006:m=15",
        f"afftdn=nf={denoise_nf}:tn=1",
        "adeclick",
        "equalizer=f=220:t=q:w=1.0:g=-1.5",
        f"equalizer=f=3500:t=q:w=1.2:g={eq_presence_db}",
        "acompressor=threshold=-20dB:ratio=2.5:attack=10:release=120",
        "loudnorm=I=-16:TP=-1.5:LRA=11",
    ])
    cmd = [
        "ffmpeg", "-v", "error", "-y",
        "-i", str(input_wav),
        "-af", af_chain,
        "-ar", str(sample_rate),
        "-ac", "1",
        str(output_wav),
    ]
    subprocess.run(cmd, check=True)


def _find_silent_runs(audio: np.ndarray, sr: int, silence_db: float, min_dur: float = 0.12) -> list[tuple[int, int]]:
    """Detect contiguous low-energy runs (pauses/breaths) using 10ms RMS windows."""
    hop = max(1, int(0.01 * sr))
    thresh = 10.0 ** (silence_db / 20.0)
    n_frames = len(audio) // hop
    if n_frames == 0:
        return []

    trimmed = audio[: n_frames * hop].reshape(n_frames, hop)
    rms = np.sqrt(np.mean(trimmed * trimmed, axis=1) + 1e-12)
    is_silent = rms < thresh

    runs: list[tuple[int, int]] = []
    start_f = None
    for i, s in enumerate(is_silent):
        if s and start_f is None:
            start_f = i
        elif not s and start_f is not None:
            if (i - start_f) * hop / sr >= min_dur:
                runs.append((start_f * hop, i * hop))
            start_f = None
    if start_f is not None and (n_frames - start_f) * hop / sr >= min_dur:
        runs.append((start_f * hop, len(audio)))
    return runs


def process_pauses_and_gate(
    audio: np.ndarray,
    sr: int,
    silence_db: float,
    gate_attenuation: float,
    max_pause: float | None,
    short_pause_min: float | None,
    short_pause_target: float | None,
    preserve_length: bool = False,
) -> tuple[np.ndarray, list[tuple[float, float, float]]]:
    """Attenuate noise/breaths in silent spans and optionally trim long/short pauses.

    Returns (cleaned_audio, edits) where each edit is (orig_start_s, orig_end_s, new_dur_s).
    """
    runs = _find_silent_runs(audio, sr, silence_db=silence_db, min_dur=0.12)
    if not runs:
        return audio, []

    fade = int(0.015 * sr)
    out_chunks: list[np.ndarray] = []
    edits: list[tuple[float, float, float]] = []
    cursor = 0

    for s_idx, e_idx in runs:
        if s_idx > cursor:
            out_chunks.append(audio[cursor:s_idx])

        seg = audio[s_idx:e_idx].copy()
        dur = len(seg) / sr

        # Softly attenuate residual hiss/breaths inside silent spans
        if len(seg) > 2 * fade:
            env = np.full(len(seg), gate_attenuation, dtype=np.float32)
            env[:fade] = np.linspace(1.0, gate_attenuation, fade, dtype=np.float32)
            env[-fade:] = np.linspace(gate_attenuation, 1.0, fade, dtype=np.float32)
            seg = seg * env
        else:
            seg = seg * gate_attenuation

        target_dur = dur
        if not preserve_length:
            if max_pause is not None and dur > max_pause:
                target_dur = max_pause
            elif short_pause_min is not None and short_pause_target is not None and dur >= short_pause_min:
                target_dur = min(dur, short_pause_target)

        if target_dur < dur - 0.01:
            keep_samples = max(int(target_dur * sr), 2 * fade)
            half = keep_samples // 2
            seg = np.concatenate([seg[:half], seg[-(keep_samples - half):]])
            edits.append((s_idx / sr, e_idx / sr, len(seg) / sr))

        out_chunks.append(seg)
        cursor = e_idx

    if cursor < len(audio):
        out_chunks.append(audio[cursor:])

    return np.concatenate(out_chunks), edits


def remap_timestamp(t: float, edits: list[tuple[float, float, float]]) -> float:
    """Map an original timestamp (seconds) after pause-trimming edits."""
    shift = 0.0
    for orig_start, orig_end, new_dur in edits:
        orig_dur = orig_end - orig_start
        removed = orig_dur - new_dur
        if t >= orig_end:
            shift += removed
        elif t > orig_start:
            # Inside trimmed pause: clamp proportionally
            ratio = (t - orig_start) / max(orig_dur, 1e-6)
            return round(orig_start - shift + ratio * new_dur, 3)
    return round(max(0.0, t - shift), 3)


def clean_file(
    input_wav: Path,
    output_wav: Path | None = None,
    lines_json_in: Path | None = None,
    lines_json_out: Path | None = None,
    preset: str = "natural",
    preserve_length: bool = False,
    max_pause: float | None = None,
    in_place: bool = False,
) -> tuple[Path, Path | None]:
    """Clean a WAV file (and optionally remap lines.json timestamps)."""
    cfg = PRESETS[preset].copy()
    if max_pause is not None:
        cfg["max_pause"] = max_pause

    if in_place:
        target_wav = input_wav
    elif output_wav is not None:
        target_wav = output_wav
    else:
        target_wav = input_wav.with_name(f"{input_wav.stem}_clean{input_wav.suffix}")

    with tempfile.TemporaryDirectory() as tmpdir:
        dsp_wav = Path(tmpdir) / "dsp.wav"
        run_ffmpeg_dsp(
            input_wav=input_wav,
            output_wav=dsp_wav,
            denoise_nf=cfg["denoise_nf"],
            anlmdn_s=cfg["anlmdn_s"],
            eq_presence_db=cfg["eq_presence_db"],
        )
        audio, sr = sf.read(str(dsp_wav), dtype="float32")

    cleaned, edits = process_pauses_and_gate(
        audio=audio,
        sr=sr,
        silence_db=cfg["silence_db"],
        gate_attenuation=cfg["gate_attenuation"],
        max_pause=cfg["max_pause"],
        short_pause_min=cfg["short_pause_min"],
        short_pause_target=cfg["short_pause_target"],
        preserve_length=preserve_length,
    )

    target_wav.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(target_wav), cleaned, sr)

    orig_dur = len(audio) / sr
    new_dur = len(cleaned) / sr
    print(f"[CLEAN] Saved: {target_wav}")
    print(
        f"[CLEAN] Preset: {preset} | Preserve Length: {preserve_length} | "
        f"Duration: {orig_dur:.2f}s -> {new_dur:.2f}s ({len(edits)} pause(s) trimmed)"
    )

    saved_json = None
    if lines_json_in and lines_json_in.exists():
        meta = json.loads(lines_json_in.read_text(encoding="utf-8"))
        for line in meta.get("lines", []):
            line["start"] = remap_timestamp(float(line["start"]), edits)
            line["end"] = remap_timestamp(float(line["end"]), edits)
        meta["duration"] = round(new_dur, 3)

        if lines_json_out:
            saved_json = lines_json_out
        elif in_place:
            saved_json = lines_json_in
        else:
            saved_json = lines_json_in.with_name(f"{lines_json_in.stem}_clean{lines_json_in.suffix}")

        saved_json.parent.mkdir(parents=True, exist_ok=True)
        saved_json.write_text(json.dumps(meta, indent=1), encoding="utf-8")
        print(f"[CLEAN] Remapped timestamps saved to: {saved_json}")

    return target_wav, saved_json


def main():
    parser = argparse.ArgumentParser(description="Post-process TTS WAV: denoise, clarity EQ, loudnorm, pause trim.")
    parser.add_argument("input_wav", help="Input WAV file to clean")
    parser.add_argument("-o", "--output", help="Output WAV path (default: <input>_clean.wav)")
    parser.add_argument("--lines-json", help="Optional lines.json to remap timestamps")
    parser.add_argument("--lines-json-out", help="Output path for remapped lines.json")
    parser.add_argument("--preset", choices=list(PRESETS.keys()), default="natural", help="Cleanup preset (default: natural)")
    parser.add_argument("--max-pause", type=float, help="Override max pause duration in seconds")
    parser.add_argument("--preserve-length", action="store_true", help="Gate noise/breaths without changing timing")
    parser.add_argument("--in-place", action="store_true", help="Overwrite input WAV (and lines.json) in-place")

    args = parser.parse_args()
    in_wav = Path(args.input_wav)
    if not in_wav.exists():
        raise SystemExit(f"Input file not found: {in_wav}")

    clean_file(
        input_wav=in_wav,
        output_wav=Path(args.output) if args.output else None,
        lines_json_in=Path(args.lines_json) if args.lines_json else None,
        lines_json_out=Path(args.lines_json_out) if args.lines_json_out else None,
        preset=args.preset,
        preserve_length=args.preserve_length,
        max_pause=args.max_pause,
        in_place=args.in_place,
    )


if __name__ == "__main__":
    main()
