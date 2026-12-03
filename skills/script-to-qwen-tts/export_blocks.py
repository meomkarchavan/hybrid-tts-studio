#!/usr/bin/env python3
"""Export segments.json to a plain-text block file for pasting into a TTS UI or custom pipeline.

Usage:
  python export_blocks.py segments.json out.txt            # clone/Base voice (default)
  python export_blocks.py segments.json out.txt --custom   # CustomVoice: adds speaker and merges base_instruct

Block format:
  === s001 | pause after: 800 ms ===
  EMOTION: ...
  INSTRUCT: ...
  TEXT: ...
"""
import argparse
import json


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("segments")
    ap.add_argument("out")
    ap.add_argument("--custom", action="store_true", help="CustomVoice mode: include speaker, merge base_instruct")
    a = ap.parse_args()

    d = json.load(open(a.segments, encoding="utf-8"))
    m, segs = d["meta"], d["segments"]
    lines = ["SETTINGS"]
    if a.custom:
        lines += ["Model: Qwen3-TTS-12Hz-1.7B-CustomVoice", f"Speaker: {m.get('speaker', '')}"]
    else:
        lines += ["Model: Qwen3-TTS-12Hz-1.7B-Base (voice clone, your own reference sample)"]
    lines += [f"Language: {m.get('language', 'Auto')}",
              "Generate each block separately, then join the clips in order, leaving the pause listed after each block."]
    if not a.custom:
        lines.append("Note: the Base model may ignore INSTRUCT. Keep EMOTION for matching a reference clip if needed.")
    lines.append("")
    for s in segs:
        ins = s.get("instruct", "")
        if a.custom:
            ins = " ".join(x for x in [m.get("base_instruct", ""), ins] if x)
        lines += [f"=== {s['id']} | pause after: {s.get('pause_after_ms', m.get('default_pause_ms', 350))} ms ===",
                  f"EMOTION: {s.get('emotion', '')}", f"INSTRUCT: {ins}",
                  f"TEXT: {s.get('tts_text') or s.get('text')}", ""]
    open(a.out, "w", encoding="utf-8").write("\n".join(lines))
    print(f"wrote {a.out} ({len(segs)} blocks)")


if __name__ == "__main__":
    main()
