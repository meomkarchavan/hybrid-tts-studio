#!/usr/bin/env python3
"""Lint a segments.json for Qwen3-TTS rendering.

Usage: python validate_segments.py segments.json [--strict]

Exit code 1 if any ERROR (or any WARN with --strict). No GPU or model needed.
Thresholds marked (heuristic) are working rules, not documented model limits.
"""
import argparse
import json
import re
import sys

MODES = {"custom", "design", "clone"}
MIN_WORDS, MAX_WORDS = 4, 45           # heuristic
MAX_INSTRUCT_CHARS = 220               # heuristic
MAX_JUMP = 2                           # heuristic: adjacent intensity change
HARD_CUT_PAUSE_MS = 600                # heuristic
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")
DEVANAGARI = re.compile("[\u0900-\u097F]")
BRACKETS = re.compile(r"\[[^\]]*\]|\{[^}]*\}")
MARKDOWN = re.compile(r"(\*\*|__|`|^#+\s)", re.M)
DIGITS = re.compile(r"\d")
ALLCAPS = re.compile(r"\b[A-Z]{2,}\b")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()

    errors, warns = [], []
    E = lambda m: errors.append(m)
    W = lambda m: warns.append(m)

    try:
        data = json.load(open(a.path, encoding="utf-8"))
    except Exception as ex:  # noqa: BLE001
        print(f"ERROR cannot read JSON: {ex}")
        return 1

    meta = data.get("meta", {})
    segs = data.get("segments", [])
    mode = meta.get("mode")
    if mode not in MODES:
        E(f"meta.mode must be one of {sorted(MODES)}, got {mode!r}")
    if not segs:
        E("no segments")
    if mode == "custom" and not meta.get("speaker"):
        E("meta.speaker required for custom mode")
    if mode == "clone" and not meta.get("voice_bank") and not meta.get("ref_audio"):
        E("clone mode needs meta.voice_bank (or meta.ref_audio + meta.ref_text)")
    if mode == "design" and not meta.get("base_instruct"):
        W("design mode: put the persona description in meta.base_instruct and keep it constant")
    if meta.get("language", "").lower() in {"hindi", "hi"}:
        E("Hindi is not an officially supported Qwen3-TTS language; use Hinglish in Roman script")

    seen = set()
    prev = None
    total_words = 0
    for i, s in enumerate(segs):
        sid = s.get("id", f"#{i}")
        tag = f"[{sid}]"
        if sid in seen:
            E(f"{tag} duplicate id")
        seen.add(sid)

        speak = s.get("tts_text") or s.get("text") or ""
        if not speak.strip():
            E(f"{tag} empty text")
            continue
        words = len(speak.split())
        total_words += words
        if words < MIN_WORDS:
            W(f"{tag} only {words} words; may sound clipped")
        if words > MAX_WORDS:
            W(f"{tag} {words} words; split it for better prosody")

        if DEVANAGARI.search(speak):
            E(f"{tag} Devanagari text; model has no official Hindi support")
        if EMOJI.search(speak):
            E(f"{tag} emoji in spoken text")
        if BRACKETS.search(speak):
            E(f"{tag} bracketed direction in spoken text")
        if MARKDOWN.search(speak):
            W(f"{tag} markdown characters in spoken text")
        if DIGITS.search(speak):
            W(f"{tag} digits in spoken text; write numbers as words")
        if "—" in speak or ";" in speak:
            W(f"{tag} em-dash or semicolon; prefer comma or full stop")
        if speak.count("!") > 2 or "!!" in speak:
            W(f"{tag} heavy '!' use; likely to overact")
        if len(ALLCAPS.findall(speak)) > 2:
            W(f"{tag} several ALL-CAPS words; keep to one stressed word")

        inten = s.get("intensity")
        if not isinstance(inten, int) or not 1 <= inten <= 5:
            E(f"{tag} intensity must be an integer 1-5")
        if not s.get("emotion"):
            W(f"{tag} missing emotion label")

        pause = s.get("pause_after_ms", meta.get("default_pause_ms"))
        if pause is None:
            E(f"{tag} no pause_after_ms and no meta.default_pause_ms")
        elif not 0 <= pause <= 3000:
            W(f"{tag} pause_after_ms {pause} outside 0-3000")

        ins = s.get("instruct", "")
        if mode in {"custom", "design"}:
            if not ins:
                W(f"{tag} no instruct; delivery will be neutral")
            if len(ins) > MAX_INSTRUCT_CHARS:
                W(f"{tag} instruct is {len(ins)} chars; shorten it")
            if re.search(r"\b(don't|do not|never|not)\b", ins, re.I):
                W(f"{tag} negative phrasing in instruct; describe the target instead")
        if mode == "clone":
            v = s.get("voice") or meta.get("default_voice")
            if not v:
                E(f"{tag} clone mode needs 'voice' (or meta.default_voice)")
            elif meta.get("voice_bank") and v not in meta["voice_bank"]:
                E(f"{tag} voice {v!r} not in meta.voice_bank")
            if ins:
                W(f"{tag} instruct is ignored by the Base/clone model")

        if prev is not None and isinstance(inten, int) and isinstance(prev["i"], int):
            jump = abs(inten - prev["i"])
            if jump > MAX_JUMP and not s.get("hard_cut") and (prev["p"] or 0) < HARD_CUT_PAUSE_MS:
                W(f"{tag} intensity jumps {prev['i']}->{inten} after {prev['id']}; "
                  f"ramp, add a pause >= {HARD_CUT_PAUSE_MS} ms, or set hard_cut")
        prev = {"id": sid, "i": inten, "p": pause}

    # rhythm check: near-uniform segment lengths sound metronomic (heuristic)
    lens = [len((s.get("tts_text") or s.get("text") or "").split()) for s in segs]
    if len(lens) >= 8:
        mean = sum(lens) / len(lens)
        var = sum((x - mean) ** 2 for x in lens) / len(lens)
        if var ** 0.5 < 0.2 * mean:
            W("segment lengths are very uniform; vary them to avoid a metronome rhythm")

    for m in errors:
        print("ERROR", m)
    for m in warns:
        print("WARN ", m)
    est_min = total_words / 150
    print(f"\n{len(segs)} segments, {total_words} words, ~{est_min:.1f} min at 150 wpm "
          f"| {len(errors)} errors, {len(warns)} warnings")
    return 1 if errors or (a.strict and warns) else 0


if __name__ == "__main__":
    sys.exit(main())
