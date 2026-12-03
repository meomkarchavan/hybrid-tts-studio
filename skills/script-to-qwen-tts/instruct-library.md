# Instruct library (starting points, not guarantees)

These are phrases to *start* from. I have not audition-tested them on every voice. The
official examples use short, concrete descriptions such as "Very happy." and "Speak in an
incredulous tone, but with a hint of panic beginning to creep into your voice." Match that
style: one sentence, concrete, an emotion plus how it sounds.

## Contents
- Formula
- Intensity ladder
- Gaming-creator palette
- Story-mode narration palette
- Tutorial / explainer palette
- Shorts palette
- Anchor (base_instruct) examples
- Things to avoid

## Formula

`<emotion> + <how it sounds> + <pace / energy>`

Example: "Excited, voice rising with energy, quick and punchy."

## Intensity ladder (same emotion, five levels)

| Level | Excitement example |
|---|---|
| 1 | Mildly pleased, relaxed and conversational. |
| 2 | Upbeat and friendly, a little brighter than normal. |
| 3 | Genuinely excited, clear lift in pitch, moderate pace. |
| 4 | Very excited, fast and punchy, emphasis on key words. |
| 5 | Explosive hype, loud and breathless, barely containing it. |

Build ladders like this for each emotion the video uses. Keep wording parallel across levels
so the only thing changing is intensity.

## Gaming-creator palette

| Emotion | Instruct starting point |
|---|---|
| hook / cold open | Confident and intriguing, slightly lowered voice, deliberate pace. |
| hype | Very excited, fast and punchy, rising energy. |
| clutch / win | Breathless disbelief turning into joy, fast, voice cracking with excitement. |
| rage / frustration | Frustrated and exasperated, tense, clipped words, a little louder. |
| fail / ironic | Dry and deadpan, flat on purpose, slightly slower. |
| jumpscare setup | Hushed and tense, quiet and slow, building dread. |
| jumpscare hit | Sudden shock, loud and startled, quick. |
| reaction / wow | Amazed and incredulous, pitch rising, short bursts. |
| tip / explainer | Friendly and clear, steady pace, helpful. |
| sarcasm | Playfully sarcastic, exaggerated and drawn-out on key words. |
| outro / CTA | Warm and genuine, relaxed pace, smiling tone. |

## Story-mode narration palette

| Emotion | Instruct starting point |
|---|---|
| scene setting | Calm and immersive storyteller, measured pace. |
| tension | Low and tense, controlled, slowing slightly. |
| emotional / sad | Soft and sorrowful, quiet, slow, a slight tremble. |
| betrayal / reveal | Stunned and quiet, then hardening, deliberate. |
| epic / climax | Intense and powerful, rising volume and pace. |
| reflective | Thoughtful and gentle, unhurried. |

## Tutorial / explainer palette

| Emotion | Instruct starting point |
|---|---|
| intro | Warm and welcoming, clear and upbeat. |
| step | Calm and clear, steady pace, easy to follow. |
| warning | Serious and firm, slightly slower, emphasis on the risk. |
| recap | Confident and concise, brisk. |

## Shorts palette (under 60 s)

Higher baseline energy than long-form, shorter segments (6-20 words), pauses 150-300 ms,
hook at intensity 4+. Keep the *same* base voice; vary intensity, not persona.

## Anchor (base_instruct) examples

Put these in `meta.base_instruct`; they describe the *voice*, not the emotion.

- "Young male gaming creator, clear and conversational, natural Indian-English cadence."
- "Calm, warm narrator, mid-range voice, unhurried storytelling."
- "Energetic, friendly presenter, bright tone, speaks clearly."

For VoiceDesign, the anchor carries the whole persona. Keep it byte-identical across every
segment. Changing one word re-rolls the voice.

## Things to avoid

- Stacking many adjectives ("angry, sad, excited, calm"): contradictory instructions blur.
- Negative instructions ("don't sound robotic"): describe the target, not the failure.
- Changing the persona wording mid-video.
- Long paragraphs of instruct. One sentence is the working rule *(heuristic)*.
- Describing sounds the model cannot make as words (laughs, gasps) as if they were tags.
  If a laugh matters, write it as spoken text ("ha, okay") and audition, or add it in editing.
