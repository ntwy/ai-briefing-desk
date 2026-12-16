"""Packaging and failure tests. Only synthetic media and the fixed scripts are used."""
from __future__ import annotations

import base64
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from briefing.core import Invalid
from .__main__ import main
from .demo import build, build_page
from .encode import verify
from .sample import EXAMPLE, FIXTURE, script
from .speech import speech_engine, verify_model
from .test_timing import voiced
from .timing import FPS, assemble, chapters


class Delivery(unittest.TestCase):
    def test_cli_read_returns_counts_and_never_opens_a_studio(self):
        stream = io.StringIO()
        with patch("video_studio.demo.build") as render, contextlib.redirect_stdout(stream):
            self.assertEqual(main(["check", str(EXAMPLE), "--previous", str(EXAMPLE)]), 0)
        info = json.loads(stream.getvalue())
        self.assertEqual(info["fingerprint"], FIXTURE)
        self.assertEqual(info["comparison"]["unchanged"], [1, 2])
        self.assertNotIn("voice", info)
        render.assert_not_called()

    def test_user_manuscript_cannot_be_given_to_demo(self):
        with patch("video_studio.demo.build") as render, contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                main(["demo", "--out", "unused", str(EXAMPLE)])
        render.assert_not_called()

    def test_no_partial_review_when_render_fails(self):
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "review"
            with patch("shutil.which", return_value="available"), \
                    patch("video_studio.demo.speech_engine", return_value=("test", voiced)), \
                    patch("video_studio.demo.build_cut", side_effect=Invalid("no video")):
                with self.assertRaises(Invalid):
                    build(target)
            self.assertEqual(list(Path(td).iterdir()), [])

    def test_wrong_model_and_sapi_failure_stop(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "lexicon-us-en.txt").write_bytes(b"not a model")
            with self.assertRaisesRegex(Invalid, "摘要"):
                verify_model(root)
            with patch("video_studio.speech.create_voice", side_effect=ImportError):
                with self.assertRaisesRegex(Invalid, "Windows"):
                    speech_engine(None, 16, root)

    def test_portable_page_has_no_media_dependency_and_does_not_mutate_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            content = b"fixed media data"
            (root / "clip.mp4").write_bytes(content)
            (root / "clip.jpg").write_bytes(content)
            pair = {"poster": "clip.jpg", "video": "clip.mp4"}
            data = {"cuts": {"short": {"files": {"wide": pair}}}}
            build_page(data, root, True)
            html = (root / "portable.html").read_text(encoding="utf8")
            encoded = base64.b64encode(content).decode()
            for mime in ("image/jpeg", "video/mp4"):
                self.assertIn(f"data:{mime};base64,{encoded}", html)
            self.assertNotIn("clip.mp4", html)
            self.assertEqual(pair["video"], "clip.mp4")
            self.assertNotIn("autoplay", html.lower())
            self.assertNotIn("fetch(", html)
            for cut in ("story", "short"):
                for beat in script(cut):
                    self.assertIn("\n  " + beat.art + ":", html)

    def test_verification_rejects_missing_titles_drift_and_clipping(self):
        beats = script("short")
        cues, _ = assemble(beats, (voiced(b.words) for b in beats))
        frames = cues[-1].end
        duration = frames / FPS
        v = dict(codec_type="video", width=1920, height=1080, codec_name="h264",
                 pix_fmt="yuv420p", duration=str(duration), avg_frame_rate=f"{FPS}/1", nb_frames=frames)
        a = dict(codec_type="audio", codec_name="aac", channels=2, sample_rate="48000",
                 duration=str(duration))
        parts = [dict(start_time=k["start"]/FPS, end_time=k["end"]/FPS, tags=dict(title=k["title"]))
                 for k in chapters(cues)]
        probe = {"streams": [v, a], "chapters": parts}
        meter = {"input_i": -16.1, "input_tp": -2.2}
        with patch("video_studio.encode.command", side_effect=lambda args: json.dumps(probe)), \
                patch("video_studio.encode.loudness", return_value=meter):
            self.assertEqual(verify("demo", "wide", cues)["av_delta_ms"], 0)
            with patch.dict(parts[0], tags={}), self.assertRaisesRegex(Invalid, "章节标题"):
                verify("demo", "wide", cues)
            with patch.dict(a, duration=duration+.1), self.assertRaisesRegex(Invalid, "音频"):
                verify("demo", "wide", cues)
            with patch.dict(meter, input_tp=0), self.assertRaisesRegex(Invalid, "真峰值"):
                verify("demo", "wide", cues)
