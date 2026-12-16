"""Frame, cache and demo boundary tests that need no speaker, server or download."""
from array import array
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from .demo import build, build_page
from .editorial import Invalid
from .paint import WHITE, label, split_caption
from .sample import script
from .speech import RATE, trim, utterance
from .timing import PER_FRAME, assemble, chapter_file, chapters, subtitles


def voiced(words):
    return array("h", [0]*800 + [800,-800]*(RATE//3) + [0]*2500)


class Timecode(unittest.TestCase):
    def test_pcm_does_not_drift(self):
        beats = script("story")
        samples = [array("h", [1000]) * (RATE*2 + 13*i+1) for i in range(len(beats))]
        cues, audio = assemble(beats, samples)
        self.assertEqual(len(cues), len(beats))
        self.assertEqual(len(audio), cues[-1].end*PER_FRAME)
        for c, chunk in zip(cues,samples):
            start = c.speech*PER_FRAME
            self.assertEqual(audio[start:start+len(chunk)],chunk)
            self.assertGreaterEqual(c.stop*PER_FRAME,start+len(chunk))
            self.assertLess(c.stop*PER_FRAME,start+len(chunk)+PER_FRAME)
            self.assertTrue(c.start <= c.speech < c.stop <= c.subtitle_end <= c.end)
        for left,right in zip(cues,cues[1:]):
            self.assertEqual(left.end,right.start)
            self.assertLessEqual(left.subtitle_end,right.speech)
        self.assertEqual(subtitles(cues).count(" --> "), len(beats))
        self.assertEqual(chapters(cues)[0]["end"],chapters(cues)[1]["start"])
        self.assertEqual(chapter_file(cues).count("[CHAPTER]"),2)
        self.assertIn("title=排队和生成",chapter_file(cues))

    def test_voice_cache_hits_only_identical_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            beat = script("story")[0]
            synth = Mock(side_effect=voiced)
            a = utterance(beat,"fictional",synth,cache)
            cached = next(cache.glob("*.wav"))
            self.assertEqual(utterance(beat,"fictional",synth,cache),a)
            synth.assert_called_once_with(beat.words)
            utterance(beat,"different",synth,cache)
            self.assertEqual(synth.call_count,2)
            cached.write_bytes(b"broken")
            with self.assertRaises(Invalid):
                utterance(beat,"fictional",voiced,cache)

    def test_silence_bad_duration_and_missing_clip(self):
        with self.assertRaises(Invalid):
            trim(array("h",[0])*RATE)
        with self.assertRaises(Invalid):
            trim(array("h",[3300])*20)
        with self.assertRaises(Invalid):
            assemble([],[])
        with self.assertRaises(ValueError):
            assemble(script("short"),[voiced("word")])

    def test_output_never_replaces_existing_work(self):
        with tempfile.TemporaryDirectory() as tmp, patch("video_studio.demo.speech_engine") as engine:
            with self.assertRaises(Invalid):
                build(Path(tmp))
            engine.assert_not_called()

    def test_boundaries_and_clipping(self):
        from .art import Artist, SIZES
        try:
            label("测", 50, 650, WHITE, "sans")
        except Invalid:
            self.skipTest("此机器缺中文字体")
        for cut in ("short","story"):
            beats = script(cut)
            cues, _ = assemble(beats,[voiced(b.words) for b in beats])
            for size,(w,h) in SIZES.items():
                art = Artist(cues,size,cut)
                with self.assertRaises(IndexError):
                    art.frame(-1)
                with self.assertRaises(IndexError):
                    art.frame(art.end)
                for c in cues:
                    lines = split_caption(c.beat.words,w-(204 if w<h else 240),56 if w<h else 64)
                    self.assertLessEqual(len(lines),2)
                    self.assertEqual("".join(lines),c.beat.words)
                    for line in lines:
                        self.assertLessEqual(label(line,56 if w<h else 64,650,WHITE,"sans").width,w-170)
                    self.assertEqual(art.frame(c.speech).size,(w,h))
                    self.assertEqual(art.frame(c.end-1).size,(w,h))

    def test_offline_page_treats_json_as_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build_page({"test":"</script><script>notData()</script>"},root)
            page = (root/"index.html").read_text(encoding="utf8")
            self.assertNotIn("</script><script>notData()",page)
            self.assertNotIn("@@DATA@@",page)
            self.assertIn("connect-src 'none'",page)
            self.assertNotIn("autoplay",page.lower())
