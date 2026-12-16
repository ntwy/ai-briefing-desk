"""Run from the repository root with python -m unittest video_studio.test_editorial."""
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from .editorial import Invalid, MAX_DOCUMENT, changed, decode, describe, fingerprint, load, sha
from .sample import EXAMPLE, FIXTURE, script


def read(doc, images=None):
    return decode(json.dumps({**doc, "fingerprint": fingerprint(doc)}).encode(), images)


def png():
    im = Image.new("RGB", (720, 390), "ivory")
    ImageDraw.Draw(im).rectangle((22, 33, 405, 128), fill="teal")
    fp = io.BytesIO()
    im.save(fp, "PNG")
    return fp.getvalue()


class Contract(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads(EXAMPLE.read_text(encoding="utf8"))
        self.rows = self.doc["export"]

    def test_upstream_fixture_is_read_only(self):
        with patch("socket.getaddrinfo", side_effect=AssertionError), \
                patch("subprocess.Popen", side_effect=AssertionError):
            p = load(EXAMPLE)
        self.assertEqual(p.identity, (7, 12, FIXTURE))
        self.assertEqual([s.event for s in p.shots], [11, 29])
        self.assertEqual(p.script, "\n".join(s["voice"] for s in self.rows))
        self.assertEqual(describe(p)["with_image"], 0)
        self.assertNotIn(self.rows[0]["voice"], str(describe(p)))
        self.assertNotIn(self.rows[0]["visual"], p.script)
        self.assertEqual("".join(b.words for b in script("short")), p.script.replace("\n", ""))

    def test_non_contiguous_repeated_story_stays_in_order(self):
        self.rows.append(copy.deepcopy(self.rows[0]))
        self.rows[-1]["voice"] = "补一句。"
        self.assertEqual([s.event for s in read(self.doc).shots], [11, 29, 11])

    def test_revision_requires_its_own_fingerprint(self):
        self.rows[0]["voice"] += "一句新话。"
        with self.assertRaisesRegex(Invalid, "指纹"):
            decode(json.dumps(self.doc).encode())
        p = read(self.doc)
        self.assertNotEqual(p.fingerprint, FIXTURE)
        self.assertEqual(changed(load(EXAMPLE), p)["new_or_changed"], [1])

    def test_metadata_change_and_reorder(self):
        before = read(self.doc)
        self.doc["caption"] = "调整后的配文。"
        after = read(self.doc)
        self.assertFalse(changed(before, after)["same_proof"])
        self.assertEqual(changed(before, after)["unchanged"], [1, 2])
        self.rows.reverse()
        self.rows.append(self.rows[0])
        diff = changed(before, read(self.doc))
        self.assertEqual(diff["moved"], [{"from": 2, "to": 1}, {"from": 1, "to": 2}])
        self.assertEqual(diff["new_or_changed"], [3])
        self.doc["issue"] += 1
        with self.assertRaises(Invalid):
            changed(before, read(self.doc))

    def test_wrong_schema_and_extra_fields(self):
        for update in ({"schema": "v2"}, {"day": "2026-02-31"}, {"issue": False},
                       {"version": 0}, {"export": []}, {"export": self.rows * 9},
                       {"personal": "不应该出现在交接里"}, {"approve": True}):
            with self.subTest(field=next(iter(update))), self.assertRaises(Invalid):
                read({**self.doc, **update})

    def test_invalid_scene_fields(self):
        for update in ({"event": True}, {"url": "http://example.org/"}, {"url": "https://localhost/"},
                       {"voice": "多行\n口播"}, {"voice": "字" * 301}, {"heading": "题" * 33},
                       {"command": "unused"}, {"image": {"sha": "../bad", "credit": "演示"}}):
            with self.subTest(field=next(iter(update))), self.assertRaises(Invalid):
                read({**self.doc, "export": [{**self.rows[0], **update}]})

    def test_aggregate_limits(self):
        for rows in ([dict(self.rows[0], event=i + 1) for i in range(13)],
                     [dict(self.rows[0], voice="甲" * 300) for _ in range(10)]):
            with self.assertRaises(Invalid):
                read({**self.doc, "export": rows})

    def test_duplicate_or_damaged_json(self):
        for raw in (b'{"issue":1,"issue":2}', b"\xff", b"["*3000, b" "*(MAX_DOCUMENT + 1)):
            with self.assertRaises(Invalid):
                decode(raw)

    def test_png_must_be_selected_and_unchanged(self):
        data = png()
        self.rows[0]["image"] = {"sha": sha(data), "credit": "演示来源"}
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            with self.assertRaises(Invalid):
                read(self.doc)
            with self.assertRaises(Invalid):
                read(self.doc, folder)
            p = folder / (sha(data) + ".png")
            p.write_bytes(data)
            self.assertEqual(describe(read(self.doc, folder))["with_image"], 1)
            self.rows[1]["image"] = self.rows[0]["image"]
            with self.assertRaises(Invalid):
                read(self.doc, folder)
            self.rows[1]["image"] = None
            p.write_bytes(data + b"x")
            with self.assertRaises(Invalid):
                read(self.doc, folder)
            self.rows[0]["image"]["sha"] = sha(b"bad")
            (folder / (sha(b"bad") + ".png")).write_bytes(b"bad")
            with self.assertRaises(Invalid):
                read(self.doc, folder)

    def test_only_the_pinned_short_can_speak_the_fixture(self):
        self.rows[0]["voice"] = "替换后的稿件。"
        with patch("video_studio.sample.load", return_value=read(self.doc)):
            with self.assertRaises(Invalid):
                script("short")
        with self.assertRaises(Invalid):
            script("production")

    def test_main_export_selected_png_and_revocation_in_process(self):
        from tests import test_edition
        case = test_edition.Edition()
        self.addCleanup(case.doCleanups)
        case.setUp()
        case.pick(2)
        raw = png()
        case.act("attach", ref="R3", captured="2022-11-10T10:05", credit="虚构出处",
                 verified="yes", png=(io.BytesIO(raw), "demo.png"))
        case.ask("explain", next="write")
        case.complete(*case.task())
        case.complete(*case.task())
        case.act("prepare", finish="yes", **{**case.fields(), "evidence_S1": "P1"})
        url = f"/edition/1/export/{case.ver()}"
        source = case.get(url).data
        with case.get(url + "/image/" + sha(raw)) as r:
            self.assertEqual(r.status_code, 200)
            (case.root / (sha(raw) + ".png")).write_bytes(r.data)
        proof = decode(source, case.root)
        self.assertEqual(proof.shots[0].credit, "虚构出处")
        self.assertEqual(proof.shots[0].image_sha, sha(raw))
        case.send("/reading/2/check", revision=1, previous="", verdict="wrong")
        self.assertEqual(case.get(url).status_code, 400)
        self.assertNotEqual(case.get(url + "/image/" + sha(raw)).status_code, 200)
        self.assertEqual(case.db.execute("select count(*) from jobs").fetchone()[0], 0)
