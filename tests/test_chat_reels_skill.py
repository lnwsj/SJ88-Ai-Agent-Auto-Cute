"""Regression tests for fresh sources, script-only work, and no paid fallback during visual edits."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import httpx

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".agents/skills/sj88-chat-reels"
sys.path.insert(0, str(SKILL / "scripts"))
import chat_batch
import voice_take
from delivery import save_in_input_folder


class ChatReelsTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.root = Path(self.work.name)
        self.source = self.root / "new footage.mp4"
        self.source.write_bytes(b"source A")
        self.batch = self.root / "batch"
        with patch.object(chat_batch, "probe_video", return_value={"duration": 18.76, "width": 2160, "height": 3840}):
            chat_batch.start(self.batch, self.source)
        self.stem = self.source.stem
        self.data = chat_batch.load(self.batch / "content.json")
        self.original = self.data["clips"][self.stem]
        template = chat_batch.load(SKILL / "references/example.content.json")
        example = next(iter(template["clips"].values()))
        self.data.update(extra_tokens=template["extra_tokens"], pronunciation=template["pronunciation"])
        for k in ("product", "shot_notes", "phrases"):
            self.original[k] = example[k]
        chat_batch.save(self.batch / "content.json", self.data)

    def test_new_batch_never_adopts_old_state(self):
        with self.assertRaisesRegex(ValueError, "already exists"):
            chat_batch.start(self.batch, self.source)
        self.source.write_bytes(b"source B, same name")
        with self.assertRaisesRegex(ValueError, "source path, SHA-256 or duration changed"):
            chat_batch.current(self.batch, self.stem)

    def test_full_preview_needs_no_cover_or_voice(self):
        chat_batch.script_preview(self.batch, self.stem)
        result = chat_batch.load(self.batch / "evidence/scripts" / (self.stem + ".json"))
        self.assertTrue(result["fits_window"])
        self.assertEqual(result["phrases"], self.original["phrases"])
        self.assertFalse(any(self.batch.rglob("*.wav")))

    def test_full_and_short_previews_are_distinct(self):
        self.original["phrases"] = self.original["phrases"][:3]
        chat_batch.save(self.batch / "content.json", self.data)
        with self.assertRaisesRegex(ValueError, "Full script is"):
            chat_batch.script_preview(self.batch, self.stem)
        chat_batch.script_preview(self.batch, self.stem, short=True)
        partial = chat_batch.load(self.batch / "evidence/scripts" / (self.stem + ".json"))
        self.assertEqual(partial["stage"], "short_preview")

    def test_repeating_a_paragraph_does_not_satisfy_length(self):
        block = self.original["phrases"][:3]
        self.original["phrases"] = block * 5
        with self.assertRaisesRegex(ValueError, "Repeated passage"):
            chat_batch.editorial_checks(self.original, {})

    def test_cues_preserve_text_and_leave_translation_to_the_editor(self):
        paragraph = self.root / "draft.txt"
        paragraph.write_text(chat_batch.script_of(self.original), encoding="utf8")
        chat_batch.suggest_cues(self.batch, self.stem, paragraph)
        proposed = chat_batch.load(self.batch / "evidence/scripts" / (self.stem + ".suggested.json"))
        self.assertEqual(chat_batch.compact(chat_batch.script_of(proposed)), chat_batch.compact(paragraph.read_text(encoding="utf8")))
        self.assertTrue(all(english == "" for _, english in proposed["phrases"]))

    def test_missing_local_receipt_and_reuse_transport_stop_before_sending(self):
        inventory, data = chat_batch.current(self.batch, self.stem)
        with self.assertRaisesRegex(ValueError, "No complete voice receipt"):
            voice_take.confirmed_take(self.batch, self.stem, inventory, data)
        sender = Mock()
        callback = voice_take.transport("reuse", self.root, "source", "ตัวอย่าง", sender)
        with self.assertRaisesRegex(RuntimeError, "HTTP is disabled"):
            callback(None, httpx.Request("POST", voice_take.INTERACTIONS_ENDPOINT))
        sender.assert_not_called()

    def test_unreviewed_text_never_leaves_driver(self):
        actual_send = Mock()
        callback = voice_take.transport("new", self.root, "source", "บทที่ตรวจ", actual_send)
        req = httpx.Request("POST", voice_take.INTERACTIONS_ENDPOINT, json={
            "model":voice_take.MODEL, "store":False, "response_format":{"type":"audio"},
            "input":[{"content":[{"type":"text","text":"different script"}]}],
        })
        with self.assertRaisesRegex(RuntimeError, "differs"):
            callback(None, req)
        actual_send.assert_not_called()

    def test_for_bot_keeps_same_named_deliveries_with_different_bytes(self):
        directory = self.root / "For bot" / "shoot"
        directory.mkdir(parents=True)
        reel = self.root / "review_reels.mp4"
        reel.write_bytes(b"first")
        first = save_in_input_folder(reel, directory, chat_batch.sha(reel))
        reel.write_bytes(b"second")
        digest = chat_batch.sha(reel)
        second = save_in_input_folder(reel, directory, digest)
        self.assertEqual(first.read_bytes(), b"first")
        self.assertEqual(second.read_bytes(), b"second")
        self.assertNotEqual(first, second)
        self.assertEqual(save_in_input_folder(reel, directory, digest), second)
        self.assertEqual(len(list(directory.glob("*_reels.mp4"))), 2)


if __name__ == "__main__":
    unittest.main()
