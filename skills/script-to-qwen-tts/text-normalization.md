# Text normalization for TTS

The official docs say the model is "markedly more robust to noisy input text", but cleaner
input still gives more predictable delivery. Normalize into `tts_text`; keep `text` untouched
for subtitles.

## Contents
- Always do
- Numbers, dates, money
- Abbreviations and gaming terms
- Usernames and brand names
- Hinglish (Roman script)
- Punctuation rules
- lexicon.json

## Always do

- Remove emoji, markdown (`*`, `#`, backticks), URLs, hashtags, bracketed directions.
- Replace em-dashes and semicolons with a comma or a full stop.
- Replace `&` with "and", `%` with "percent", `+` with "plus" where spoken.
- Write one sentence per idea; avoid nested parentheses.
- Keep sentences speakable in one breath (roughly under 25 words) *(heuristic)*.

## Numbers, dates, money

| Written | Spoken form |
|---|---|
| 1,200 | one thousand two hundred |
| 3.5x | three point five times |
| 2026 | twenty twenty-six |
| 15/12 | fifteenth of December |
| Rs 499 / ₹499 | four hundred ninety-nine rupees |
| 10K | ten thousand (or ten K, if that is how the creator says it) |
| #1 | number one |
| 4v1 | four versus one |
| 12-0 | twelve nil / twelve zero (match how the creator says it) |

Prefer the creator's own spoken habit over a rule. Ask once, then record it in the lexicon.

## Abbreviations and gaming terms

Decide per term whether it is **spelled** or **said as a word**, and respell accordingly.

| Term | Typical spoken | tts_text suggestion |
|---|---|---|
| GG | gee gee | "G G" or "gee gee" |
| FPS | eff pee ess | "F P S" |
| K/D | kay dee | "K D" |
| NPC | en pee see | "N P C" |
| RNG | are en gee | "R N G" |
| OP | oh pee | "O P" |
| HP | aitch pee | "H P" |
| BGMI | bee gee em eye | "B G M I" |
| noob | noob | keep as is |

Spell acronyms with spaces between letters to stop the model reading them as words. Test one
instance per video, since behaviour can vary by voice.

## Usernames and brand names

- Split CamelCase into words if it should be read as words ("Kat Ura").
- For tricky names, use a phonetic respelling and keep the original in `text`.
- Game titles in other languages or with unusual spelling (Elden Ring is fine; names like
  "Genshin", "Tekken", "Cyberpunk" usually work; verify rare ones in the audition set).

## Hinglish (Roman script)

Hindi is **not** an officially supported language. Practical approach, all to be tested:

1. Write Hindi words in simple Roman spelling that an English reader would pronounce roughly
   right: "yaar", "bhai", "scene", "mast", "kya baat hai".
2. Send as `language="English"` or `"Auto"` and compare both on the same lines.
3. Avoid ambiguous vowels: prefer "kaise" over "kese", "nahi" over "nahin" if the voice
   reads one better. Record winners in the lexicon.
4. Keep code-switching natural: do not translate fixed phrases mid-sentence.
5. If Hinglish is consistently poor, options: a clone voice whose reference clip is a native
   Hinglish speaker (the model imitates delivery, not guaranteed for pronunciation), or use a
   different TTS engine for the Hindi-heavy lines and stitch.

## Punctuation rules

- `...` hesitant or trailing beat. One per segment at most.
- `?` genuine questions and incredulity.
- `!` real emphasis; at most one per sentence, rarely consecutive.
- Commas = micro-breaths. Add one where a human would breathe.
- CAPS: one stressed word per segment, maximum. Whole lines in caps read as shouting or get mangled.
- Avoid `*` `~` and kaomoji; the official clone example includes a kaomoji in noisy-text
  testing, but do not rely on it for delivery.

## lexicon.json

User-owned and reusable across videos.

```json
{
  "BGMI": "B G M I",
  "Valorant": "Val-or-ant",
  "YourChannelName": "Your Channel Name",
  "GG": "gee gee"
}
```

Apply as whole-word, case-sensitive replacements on `tts_text` only. Add a term whenever the
audition reveals a mispronunciation.
