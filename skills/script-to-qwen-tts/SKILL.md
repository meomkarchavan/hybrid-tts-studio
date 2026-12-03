---
name: script-to-qwen-tts
description: Convert a normal written YouTube/video script into a Qwen3-TTS (12Hz 1.7B) ready segments file with normalized spoken text, beat-based splits, per-segment emotion `instruct` strings, pauses and a voice plan, then render, stitch and refine it into human-sounding voiceover (plus SRT subtitles). Use this whenever the user mentions Qwen TTS, Qwen3-TTS, AI voiceover or narration from a script, making TTS sound emotional/natural/human, converting a script for text-to-speech, or tuning TTS delivery, even if they never say "skill", "segments" or "instruct".
---

# script-to-qwen-tts

Turns a script written for the eye into a script written for the ear, then into a
`segments.json` that Qwen3-TTS can perform with emotion and flow. Includes a renderer
(`scripts/synthesize.py`) and a linter (`scripts/validate_segments.py`).

## What the model actually does (verified against the official repo, Jan 2026 release)

Read this before designing anything. These facts decide the whole approach.

1. **Emotion is controlled per generate call by a natural-language `instruct` string.**
   There is no documented inline tag syntax (no `[laugh]`, `<pause>`). Emotion changes
   happen *between* calls, so the script must be cut into segments at emotional beats.
2. **Which model accepts `instruct`:**
   - `1.7B-CustomVoice` (9 fixed speakers, English ones: `Ryan`, `Aiden`): yes.
   - `1.7B-VoiceDesign` (voice described in words): yes, and the instruct *is* the voice.
   - `1.7B-Base` (voice clone): **no `instruct` parameter**. Emotion comes from the
     reference clip plus the text itself.
   - `0.6B-CustomVoice`: instruct is silently ignored.
3. **Languages (official):** zh, en, ja, ko, de, fr, ru, pt, es, it. **Hindi is not on the
   list.** Hinglish written in Roman script and sent as `language="English"` is the
   practical route, but it is *untested here*; always audition before committing.
4. **Voice consistency:** VoiceDesign re-samples the voice on every call, so long videos can
   drift. The official README's fix is "Voice Design then Clone": design a short reference
   clip, build a reusable prompt with `create_voice_clone_prompt`, then clone from it.
5. **Per-call ceiling:** `max_new_tokens` defaults to 2048 on a 12Hz codec, roughly 170 s of
   audio. Segments should be nowhere near that; short segments also perform better.
6. **Sampling is stochastic** (`do_sample=True`, `temperature=0.9`, `top_k=50` by default).
   Two takes of the same line differ. This is useful: generate 2-3 takes and pick.

Anything below marked *(heuristic)* is my working rule, not documented behaviour. Test it.

## Step 0: Intake (ask only what is missing, one short question)

Defaults if the user does not say: mode `custom`, speaker `Ryan`, language `English`,
rewrite level `light`, GPU `cuda:0`.

- **Voice mode:**
  - `custom`: most reliable emotion control, limited voices. Default.
  - `design`: describe any voice; add the Voice-Design-then-Clone step if the video is long.
  - `clone`: use the creator's own voice (3+ s reference). Emotion comes from a **voice
    bank**: several reference clips, one per emotional state (see Step 5).
- **Language / script style:** English, Hinglish (Roman script), or other supported language.
  If the script is in Devanagari, say plainly that Hindi is unsupported by the model and
  offer Hinglish transliteration.
- **Content type:** gaming commentary, story-mode narration, tutorial, Shorts, etc. This
  selects the emotional register (see `references/instruct-library.md`).
- Check for an existing `style-profile.json` from earlier videos and reuse it.

## Step 1: Clean the script

Remove everything that is not spoken: `[B-roll]`, `(on screen text)`, timestamps, speaker
labels, markdown, emoji, hashtags, URLs read aloud (replace with spoken form or drop).
Keep the original line in `text` (for subtitles) and put the spoken version in `tts_text`.

## Step 2: Spoken-form rewrite (controlled by rewrite level)

- `none`: no wording changes, only Step 3 normalization.
- `light` (default): contractions, split run-on sentences, remove parentheticals and
  semicolons, replace written-only phrasing ("furthermore") with spoken equivalents.
  Meaning and the creator's jokes stay untouched.
- `full`: only on request. Rewrites for rhythm, varies sentence length, adds sparse
  fillers ("okay so", "listen"). Show the user a before/after sample first.

Never invent facts, stats, or game details. Never add filler more often than about once
per 8-10 sentences *(heuristic)*; overdone fillers sound fake faster than flat delivery.

## Step 3: Normalize text for the model

Follow `references/text-normalization.md`: numbers, abbreviations, gaming terms, usernames,
pronunciation respellings, and the user's `lexicon.json` if present. Apply respellings to
`tts_text` only.

## Step 4: Segment by emotional beat

Cut at **meaning and emotion boundaries**, not at a fixed character count.

- One segment = one beat = one emotional colour. Typically 1-3 sentences.
- Soft target: 8-35 words per segment *(heuristic)*. Under 4 words sounds clipped; over 45
  tends to flatten. The linter warns outside this range.
- Never split inside a clause. Never separate a setup from its punchline if the same
  emotion carries both; do split when the emotion flips (setup calm, punchline loud).
- Vary segment length on purpose. Uniform lengths produce a metronome rhythm.
- Hook (first 1-2 segments) and outro get their own segments and the most deliberate delivery.

## Step 5: Assign delivery to each segment

For every segment set: `emotion` (label), `intensity` (1-5), `instruct`, `pause_after_ms`.

**Instruct formula:** `<emotion> + <how it sounds> + <pace/energy>`, in English even for
non-English text unless the text language has native instruct examples. Keep it to one
short sentence, positive phrasing ("speak warmly and a little slower", not "don't be flat").
Pull starting phrases from `references/instruct-library.md`.

**Anchor + delta (anti-drift):** put the constant description of the voice in
`meta.base_instruct` and keep each segment's `instruct` to the *change* only. The renderer
joins them. This keeps the voice stable while the emotion moves *(heuristic)*.

**Prevent thrash:** adjacent segments should not jump more than 2 intensity levels unless
`pause_after_ms >= 600` or the segment sets `"hard_cut": true`. Ramp up (2, 3, 4, 5) into a
peak, ramp down after it. The linter flags violations.

**Punctuation as prosody** (community-observed, verify per voice, not documented):
`...` for a trailing or hesitant beat, `?` and `!` for lift, a comma for a micro-breath,
sparing CAPS for one stressed word per segment. Avoid chains like `!!!` or all-caps lines.

**Pauses live in `pause_after_ms`, not in the text.** The renderer trims each clip's
leading/trailing silence, then inserts exactly the pause you specify. Defaults: 250 ms
between sentences of the same beat, 400-600 ms between beats, 800-1200 ms before a reveal
or after a hook line *(heuristic)*.

**Clone mode (voice bank):** no instruct is accepted, so set `"voice": "<bank key>"`
instead and define the bank in `meta.voice_bank` (each key: `ref_audio`, `ref_text`).
Suggested bank for a creator: `neutral`, `hype`, `calm`, `serious`, `angry/frustrated`.
Each reference is 5-15 s of the creator (or designed voice) actually performing that emotion,
clean audio, with an exact transcript. The model imitates the reference's delivery, so the
reference *is* the emotion control. (This is my design inference from how cloning works;
audition it.)

## Step 6: Write and lint

Write `segments.json` (schema below), then run:

```bash
python scripts/validate_segments.py segments.json
```

Fix every ERROR. Fix WARNs unless there is a reason. Show the user a compact table
(`id | emotion/intensity | text start | pause`), not the raw JSON, unless they ask.

### Export as plain text (for pasting or custom pipelines)

```bash
python scripts/export_blocks.py segments.json blocks.txt            # clone/Base voice
python scripts/export_blocks.py segments.json blocks.txt --custom   # CustomVoice preset speaker
```

For clone voices, the exported `INSTRUCT:` lines contain only the delivery (no voice
description), because the reference clip supplies the voice. The Base model may ignore
them, so test once: same line, same seed, calm vs angry instruct. If the clips match,
switch to the voice-bank approach and match on the `EMOTION:` line.

## Step 7: Render, audition, refine

```bash
# audition first: 4 representative segments x 3 takes, nothing else
python scripts/synthesize.py segments.json --out out --only s001,s008,s015,s030 --takes 3

# full render once the voice and delivery are approved
python scripts/synthesize.py segments.json --out out
```

Outputs: `out/final.wav`, `out/timeline.json`, `out/subtitles.srt` (one cue per segment,
built from the original `text`), and per-segment clips in `out/segments/`. Clips are cached
by a hash of text + instruct + voice + settings, so editing one line re-renders only that line.

Use `--mock` to dry-run the pipeline without a GPU (writes tones, no model).

**Audition set:** hook, a high-energy beat, a quiet/serious beat, the outro. Judge those
four before rendering 10 minutes of audio. Pick winners with `"take": N` on the segment.

### Symptom -> fix

| Symptom | First thing to try |
|---|---|
| Flat / newsreader | Raise intensity by 1; make instruct concrete ("bursts with excitement, fast"); shorten the segment; add `!`/`?` where natural |
| Overacting / comedic | Lower intensity by 1; shorten instruct; remove CAPS and `!!` |
| Voice drifts between segments | Move constant traits into `base_instruct`; switch to `custom`; or use Voice-Design-then-Clone |
| Robotic rhythm | Vary segment lengths; break parallel sentence structures; add a 600 ms pause before a punchline |
| Rushed | Add "slightly slower" to instruct; add commas; split the segment |
| Mispronounced word | Respell in `tts_text`; add to `lexicon.json` |
| Emotion bleeds into next line | Larger `pause_after_ms`; reduce intensity gap; set `hard_cut` |
| Babbling / cut-off tail | Split segment; reduce `max_new_tokens`; retake |
| Hinglish sounds accented | Try `language: "Auto"`; try more English-leaning spelling; accept a clone voice with a native-accent reference |

Change **one variable at a time** and re-audition the same four segments. Record what
worked in `style-profile.json`.

## Style profile (persist across videos)

After the user approves a voice, save `style-profile.json` next to the script:
`mode, speaker/persona, base_instruct, language, default_pause_ms, intensity-to-instruct
map, voice_bank, seed, gen params, lexicon path`. Next video: load it, skip Steps 0 and 5
setup, and only re-segment.

## segments.json schema

```json
{
  "meta": {
    "mode": "custom",
    "speaker": "Ryan",
    "language": "English",
    "base_instruct": "Energetic young gaming creator, clear and conversational.",
    "default_pause_ms": 350,
    "seed": 1234,
    "gen": {"temperature": 0.85, "top_p": 0.95},
    "voice_bank": {}
  },
  "segments": [
    {
      "id": "s001",
      "text": "Original line for subtitles.",
      "tts_text": "Spoken, normalized line sent to the model.",
      "emotion": "hype",
      "intensity": 4,
      "instruct": "Burst in with excitement, fast and punchy.",
      "pause_after_ms": 500,
      "take": 1,
      "hard_cut": false,
      "voice": null
    }
  ]
}
```

Required per segment: `id`, `text` (or `tts_text`), `emotion`, `intensity`, `pause_after_ms`.
`instruct` is required for `custom`/`design`; `voice` is required for `clone`.

## Setup notes (give to the user when they need to run it)

```bash
conda create -n qwen3-tts python=3.12 -y && conda activate qwen3-tts
pip install -U qwen-tts soundfile numpy
# optional, reduces VRAM: pip install -U flash-attn --no-build-isolation
```

Models download automatically on first load (`Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice`,
`...-VoiceDesign`, `...-Base`). The renderer picks the right one from `meta.mode`.
