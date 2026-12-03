"""Tests for image generation plumbing (uses a fake pipeline - no model download needed)."""
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("SATVEX_DATA_DIR", tempfile.mkdtemp(prefix="satvex_test_"))

import database  # noqa: E402
from ai import assistant  # noqa: E402
from features import imagegen  # noqa: E402

try:
    from PIL import Image
except ImportError:  # Pillow arrives with Install_Image_Generation.bat
    Image = None


class ImageCommandTests(unittest.TestCase):
    def test_image_commands(self):
        cases = {
            "draw a cat wearing a hat": "a cat wearing a hat",
            "generate an image of mountains at sunset": "mountains at sunset",
            "can you make a picture of a red car?": "a red car",
            "draw me a picture of a castle": "a castle",
            "/image neon city": "neon city",
            "paint a lighthouse in a storm": "a lighthouse in a storm",
        }
        for text, prompt in cases.items():
            self.assertEqual(assistant.understand_command(text), {"action": "IMAGE", "prompt": prompt}, text)

    def test_not_image_commands(self):
        self.assertEqual(assistant.understand_command("how do I draw a circle in python?")["action"], "CHAT")
        self.assertEqual(assistant.understand_command("create a task called draw logo")["action"], "ADD_TASK")
        self.assertEqual(assistant.normalize_command({"action": "IMAGE", "prompt": ""}), {"action": "CHAT"})


class FakePipe:
    def __init__(self):
        self.calls = []
        self._interrupt = False

    def __call__(self, prompt, num_inference_steps, guidance_scale, width, height, generator, callback_on_step_end):
        self.calls.append(prompt)
        for step in range(num_inference_steps):
            callback_on_step_end(self, step, 0, {})
        return mock.Mock(images=[Image.new("RGB", (width, height), "teal")])


@unittest.skipIf(Image is None, "Pillow not installed")
class GenerateTests(unittest.TestCase):
    def setUp(self):
        if database.DATABASE_PATH.exists():
            database.DATABASE_PATH.unlink()
        database.initialize_database()
        self.pipe = FakePipe()
        patches = [mock.patch.object(imagegen, "is_installed", return_value=True),
                   mock.patch.object(imagegen, "_load", return_value=self.pipe),
                   mock.patch.object(imagegen, "_make_generator", return_value=None)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_generate_saves_and_records(self):
        steps = []
        rec = imagegen.generate("a  fox in a library", style="Watercolor", size="Portrait 512x768",
                                quality="Detailed (4 steps)", seed=42, progress=lambda s, n: steps.append((s, n)))
        self.assertEqual(steps, [(1, 4), (2, 4), (3, 4), (4, 4)])
        self.assertIn("watercolor painting", self.pipe.calls[0])
        self.assertTrue(rec["path"].exists())
        self.assertEqual((rec["width"], rec["height"], rec["seed"], rec["prompt"]), (512, 768, 42, "a fox in a library"))
        with Image.open(rec["path"]) as img:
            self.assertEqual(img.text.get("prompt"), "a fox in a library")
        ref = imagegen.image_ref(rec)
        self.assertEqual(imagegen.IMAGE_REF.findall("text\n\n" + ref), [rec["filename"]])
        self.assertEqual(imagegen.resolve_ref(rec["filename"]), rec["path"])
        self.assertIsNone(imagegen.resolve_ref("..\\..\\satvex.db"))  # can't escape the images folder
        self.assertEqual(imagegen.list_images()[0]["id"], rec["id"])
        imagegen.delete_image(rec["id"])
        self.assertFalse(rec["path"].exists())
        self.assertEqual(imagegen.list_images(), [])

    def test_cancel(self):
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(imagegen.ImageGenCancelled):
            imagegen.generate("anything", cancel=cancel)
        self.assertEqual(imagegen.list_images(), [])

    def test_busy_and_empty(self):
        with self.assertRaises(imagegen.ImageGenError):
            imagegen.generate("   ")
        imagegen._lock.acquire()
        try:
            with self.assertRaisesRegex(imagegen.ImageGenError, "Another image"):
                imagegen.generate("a tree")
        finally:
            imagegen._lock.release()


class NotInstalledTests(unittest.TestCase):
    def test_not_installed_message(self):
        with mock.patch.object(imagegen, "is_installed", return_value=False):
            with self.assertRaisesRegex(imagegen.ImageGenError, "Install_Image_Generation.bat"):
                imagegen.generate("a tree")


if __name__ == "__main__":
    unittest.main()
