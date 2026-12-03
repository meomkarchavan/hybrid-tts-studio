"""Unit tests for hybrid_tts core text parsing, splitting, and timestamp remapping."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import clean_audio
import generate


class TestParseBlockScript(unittest.TestCase):
    def test_returns_empty_when_no_headers(self):
        self.assertEqual(generate.parse_block_script("Just plain text."), [])

    def test_parses_blocks_units_and_instruct_precedence(self):
        script = (
            "=== s001 | pause after: 800 ms ===\n"
            "EMOTION: excited\n"
            "INSTRUCT: Speak with bright energy\n"
            "TEXT: Hello world.\n"
            "Second line.\n\n"
            "=== s002 | pause after: 1.5 s ===\n"
            "EMOTION: calm\n"
            "TEXT: Quiet moment.\n\n"
            "=== s003 ===\n"
            "TEXT:   \n\n"
            "=== s004 ===\n"
            "TEXT: Default gap line.\n"
        )
        chunks = generate.parse_block_script(script, default_gap=0.45)
        self.assertEqual(len(chunks), 3)

        self.assertEqual(chunks[0]["text"], "Hello world. Second line.")
        self.assertEqual(chunks[0]["instruct"], "Speak with bright energy")
        self.assertEqual(chunks[0]["emotion"], "Speak with bright energy")
        self.assertEqual(chunks[0]["emotion_label"], "excited")
        self.assertAlmostEqual(chunks[0]["gap"], 0.8)

        self.assertEqual(chunks[1]["text"], "Quiet moment.")
        self.assertEqual(chunks[1]["instruct"], "calm")
        self.assertEqual(chunks[1]["emotion_label"], "calm")
        self.assertAlmostEqual(chunks[1]["gap"], 1.5)

        self.assertEqual(chunks[2]["text"], "Default gap line.")
        self.assertAlmostEqual(chunks[2]["gap"], 0.45)


class TestSplitTextSmart(unittest.TestCase):
    def test_pause_and_beat_markers(self):
        text = (
            "[excited] First line.\n"
            "[pause 0.8]\n"
            "Second line.\n"
            "[beat]\n"
            "Third line."
        )
        chunks = generate.split_text_smart(text, mode="paragraph", para_gap=0.45)
        self.assertEqual(len(chunks), 3)
        self.assertEqual(chunks[0], {"text": "First line.", "emotion": "excited", "gap": 0.8})
        self.assertEqual(chunks[1], {"text": "Second line.", "emotion": None, "gap": 0.6})
        self.assertEqual(chunks[2], {"text": "Third line.", "emotion": None, "gap": 0.45})

    def test_paragraph_mode_groups_long_paragraphs(self):
        text = "First sentence is here. Second sentence is here. Third sentence is here."
        chunks = generate.split_text_smart(
            text, mode="paragraph", max_chars=48, flow_gap=0.10, para_gap=0.45
        )
        self.assertEqual(len(chunks), 2)
        self.assertEqual(chunks[0]["text"], "First sentence is here. Second sentence is here.")
        self.assertAlmostEqual(chunks[0]["gap"], 0.10)
        self.assertEqual(chunks[1]["text"], "Third sentence is here.")
        self.assertAlmostEqual(chunks[1]["gap"], 0.45)

    def test_sentence_mode_preserves_ellipsis(self):
        text = "[whisper] Wait... what happened? Nobody knows!"
        chunks = generate.split_text_smart(
            text, mode="sentence", flow_gap=0.10, para_gap=0.45
        )
        self.assertEqual(
            chunks,
            [
                {"text": "Wait... what happened?", "emotion": "whisper", "gap": 0.10},
                {"text": "Nobody knows!", "emotion": "whisper", "gap": 0.45},
            ],
        )

    def test_autodetects_block_script(self):
        text = "=== s001 | pause after: 500 ms ===\nTEXT: Block line."
        chunks = generate.split_text_smart(text, mode="sentence")
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0]["text"], "Block line.")
        self.assertAlmostEqual(chunks[0]["gap"], 0.5)


class TestRemapTimestamp(unittest.TestCase):
    def test_no_edits(self):
        self.assertEqual(clean_audio.remap_timestamp(1.2346, []), 1.235)

    def test_before_inside_and_after_edits(self):
        # Pause 1: [1.0, 2.5] (1.5s) trimmed to 0.5s (1.0s removed)
        # Pause 2: [4.0, 5.0] (1.0s) trimmed to 0.4s (0.6s removed)
        edits = [(1.0, 2.5, 0.5), (4.0, 5.0, 0.4)]

        # Before first edit: unchanged
        self.assertEqual(clean_audio.remap_timestamp(0.75, edits), 0.75)
        # Midpoint inside first edit: 1.0 + 0.5 * 0.5 = 1.25
        self.assertEqual(clean_audio.remap_timestamp(1.75, edits), 1.25)
        # Between edits: shifted by 1.0s
        self.assertEqual(clean_audio.remap_timestamp(3.2, edits), 2.2)
        # Midpoint inside second edit: 4.0 - 1.0 + 0.5 * 0.4 = 3.2
        self.assertEqual(clean_audio.remap_timestamp(4.5, edits), 3.2)
        # After both edits: shifted by 1.6s
        self.assertEqual(clean_audio.remap_timestamp(6.0, edits), 4.4)


class TestRemoteAndUrlHelpers(unittest.TestCase):
    def test_resolve_colab_url_error_mentions_loca_lt(self):
        with patch.dict("os.environ", {}, clear=True), patch.object(
            generate, "COLAB_URL_FILE", Path("nonexistent_colab_url_file")
        ):
            with self.assertRaises(SystemExit) as ctx:
                generate.resolve_colab_url(None)
            self.assertIn("loca.lt", str(ctx.exception))
            self.assertNotIn("trycloudflare.com", str(ctx.exception))

    def test_generate_remote_colab_skips_empty_items(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            out_wav = Path(tmpdir) / "out.wav"
            with self.assertRaises(SystemExit) as ctx:
                generate.generate_remote_colab(
                    server_url=None,
                    lines=["", "   ", {"text": ""}, {"text": "  \n\t "}],
                    output_path=out_wav,
                    voice="my_voice",
                    gap_seconds=0.12,
                    default_instruct=None,
                    lines_json_path=None,
                    cache_dir=Path(tmpdir) / "cache",
                )
            self.assertIn("No audio was generated", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
