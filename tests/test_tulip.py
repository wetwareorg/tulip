from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from struct import unpack
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from ref import tulip
from ref.substitute_lexeme_adapter import verify_and_extract_nltk_archive
from traces import generate


ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "frame.json").read_bytes())
BIRTHDAY = "combine-lines-birthday.jsonl"
FLIGHT = "fly-autopilot-flight.jsonl"
SLICE = "substitute-lexeme-slice.jsonl"


def load(name):
    return [json.loads(line) for line in (ROOT / "traces" / name).read_bytes().splitlines()]


class CanonicalTests(unittest.TestCase):
    def test_jcs_rfc_example(self):
        value = {"numbers": [333333333.33333329, 1e30, 4.50, 2e-3, 1e-27],
                 "string": "€$\x0f\nA'B\"\\\"/", "literals": [None, True, False]}
        self.assertEqual(tulip.jcs(value).decode(),
                         r"""{"literals":[null,true,false],"numbers":[333333333.3333333,1e+30,4.5,0.002,1e-27],"string":"€$\u000f\nA'B\"\\\"/"}""")

    def test_jcs_utf16_and_binary64_boundaries(self):
        self.assertEqual(tulip.jcs({"\ufffd": 1, "😀": 2}), '{"😀":2,"�":1}'.encode())
        for raw, number in (
            ("8000000000000000", "0"), ("0000000000000001", "5e-324"),
            ("7fefffffffffffff", "1.7976931348623157e+308"),
            ("444b1ae4d6e2ef4f", "999999999999999900000"),
            ("444b1ae4d6e2ef50", "1e+21"), ("3eb0c6f7a0b5ed8d", "0.000001"),
        ):
            with self.subTest(raw=raw):
                value = unpack(">d", bytes.fromhex(raw))[0]
                self.assertEqual(tulip.jcs(value), number.encode())
        with self.assertRaises(ValueError):
            tulip.jcs(float("inf"))
        with self.assertRaises(UnicodeEncodeError):
            tulip.jcs("\ud800")

    def test_millibits(self):
        self.assertEqual([tulip.bits_from_outcomes(k) for k in (1, 2, 3, 36830)], [0, 1, 1.585, 15.169])
        with self.assertRaises(ValueError):
            tulip.bits_from_outcomes(0)


class ReplayTests(unittest.TestCase):
    def assert_refusal(self, events, code, predicate, cfg=CFG, **kwargs):
        result = tulip.replay(events, cfg, **kwargs)
        self.assertEqual((result.code, result.predicate), (code, predicate), result)
        self.assertTrue(result.field and result.detail)
        return result

    def test_golden_roots_and_byte_identical_regeneration(self):
        for name, maker in ((BIRTHDAY, generate.birthday), (FLIGHT, generate.flight),
                            (SLICE, generate.substitution)):
            with self.subTest(name=name):
                events = load(name)
                expected = CFG["traces"][name]
                result = tulip.replay({"events": events, "root": expected}, CFG)
                self.assertTrue(result.ok, result)
                self.assertEqual(result.root, expected)
                self.assertEqual(b"".join(tulip.jcs(e) + b"\n" for e in maker(CFG)),
                                 (ROOT / "traces" / name).read_bytes())
        birthday = load(BIRTHDAY)[5]["body"]
        self.assertEqual(birthday["key"], "12660673886515")
        self.assertEqual(len(birthday["text"].splitlines()), 14)
        self.assertIn("Three April perfumes", birthday["text"].splitlines()[6])
        flight = load(FLIGHT)
        self.assertEqual([e["body"]["key"][-1] for e in flight if e["kind"] == "text"],
                         ["1", "4", "9", "5", "6", "11", "11", "12", "15", "21"])
        self.assertEqual(load(SLICE)[4]["body"]["clamped"], [0])

    def test_pin_and_refusal_order(self):
        events = load(SLICE)
        events[2]["world"] = "machine"
        body = events[4]["body"]["constraint"]
        body["corpus"] = "corpus:missing"
        body["params"]["lexicon"] = "corpus:montypython"
        self.assert_refusal(events, "not_public_domain", "T1")
        body["params"]["lexicon"] = "corpus:reference-lexicon"
        self.assert_refusal(events, "unpinned", "T1")
        body["corpus"] = "corpus:raven"
        body["params"]["lexicon"] = "/usr/share/dict/words"
        self.assert_refusal(events, "unpinned", "T1")

    def test_drift_source_pin_and_text(self):
        events = load(BIRTHDAY)
        cfg = deepcopy(CFG)
        cfg["corpora"]["corpus:shakespeare-sonnets"]["digest"] = "sha256:" + "0" * 64
        self.assert_refusal(events, "drift", "T1", cfg)
        events[5]["body"]["text"] += " different bytes"
        self.assert_refusal(events, "drift", "T8")

    def test_substitution_tagger_or_tool_data_drift(self):
        events = load(SLICE)
        raw = (ROOT / "traces/raven.json").read_bytes()
        altered = json.loads(raw)
        altered["tokens"][0]["tag"] = None
        data = tulip.jcs(altered)
        self.assert_refusal(events, "drift", "T1", corpora={"corpus:raven": data})
        cfg = deepcopy(CFG)
        cfg["reference_inputs"]["corpus:raven"]["digest"] = "sha256:" + sha256(data).hexdigest()
        self.assert_refusal(events, "drift", "T8", cfg, corpora={"corpus:raven": data})

    def test_unrepaired_sonnets(self):
        cfg = deepcopy(CFG)
        del cfg["corpora"]["corpus:shakespeare-sonnets"]["repair"]
        self.assert_refusal(load(BIRTHDAY), "ragged", "T2", cfg)

    def test_bad_keys_and_fixed_point(self):
        events = load(BIRTHDAY)
        events[3]["body"]["picked"] = "01011970"
        self.assert_refusal(events, "bad_key", "T3")
        for skill, method, values in (
            ("combine-lines", "age", ["02291901"]),
            ("combine-lines", "original", ["0"]),
            ("combine-lines", "position", ["0", "23.456"]),
            ("combine-lines", "position", ["12.3451", "23.456"]),
            ("substitute-lexeme", None, ["0"]),
            ("substitute-lexeme", None, ["-1"]),
        ):
            with self.subTest(method=method, values=values), self.assertRaises(tulip.TulipRefusal) as error:
                tulip.derive(skill, method, values, CFG)
            self.assertEqual(error.exception.code, "bad_key")
        self.assertEqual(tulip.derive("combine-lines", "position", ["12.345", "23.456"], CFG), "29242421451855")
        self.assertEqual(tulip.derive("combine-lines", "machine", ["126606738865156"], CFG), "12660673886515")
        with self.assertRaises(tulip.TulipRefusal) as error:
            tulip.substitute_lexeme("", [], ["a", "b"], 2)
        self.assertEqual(error.exception.code, "bad_key")

    def test_not_offered_free_text_and_hidden_verse_row(self):
        events = load(BIRTHDAY)
        events[2]["body"]["picked"] = "A sentence the Reader wrote."
        self.assert_refusal(events, "not_offered", "T4")
        t = generate.Trace(CFG, ("digits", "stop"))
        method = t.choice("digits", 2)
        picks = []
        for i in range(14):
            offer = generate.options(*("012345678" if i == 0 else "0123456789"))
            t.hinge = t.add("hinge", {"offered": offer})
            picks.append(t.choice("0", len(offer), offer=offer))
        t.add("key", {"skill": "combine-lines", "seed": "reader", "derivation": "digits", "k": "0" * 14},
              method, *picks)
        self.assert_refusal(t.events, "not_offered", "T4")

    def test_self_choice(self):
        events = load(BIRTHDAY)
        events[2]["body"]["actor"] = "agent"
        self.assert_refusal(events, "self_choice", "T4")

    def test_unengaged(self):
        events = load(FLIGHT)
        events[0]["body"]["node"] = "11"
        self.assert_refusal(events, "unengaged", "T13")
        events = load(FLIGHT)
        events[8]["body"]["heading"] = 999
        self.assert_refusal(events, "unengaged", "T13")
        events = load(FLIGHT)
        take = next(e for e in events if e["kind"] == "choice" and e["body"]["picked"] == "take")
        hinge = take["cites"][1]
        next_pick = events[take["seq"]]
        next_pick.update(world="machine", kind="reflex", cites=[4, hinge],
                         body={"heading": 4, "percept": {"node": "11", "offered": ["first", "second"]},
                               "picked": "first", "bits": 0})
        self.assert_refusal(events, "unengaged", "T13")

    def test_stateful(self):
        for extra in (False, True):
            events = load(FLIGHT)
            reflex = [e for e in events if e["kind"] == "reflex"][-1]
            if extra:
                reflex["body"]["percept"]["visits"] = 2
            else:
                reflex["body"]["picked"] = "second"
            self.assert_refusal(events[:reflex["seq"]], "stateful", "T13")

    def test_closed_loop(self):
        events = load(SLICE)[:5]
        next_text = deepcopy(events[-1])
        next_text["seq"] += 1
        events.append(next_text)
        self.assert_refusal(events, "closed_loop", "T7")
        next_text["body"]["constraint"]["params"]["lexicon"] = 5
        self.assert_refusal(events, "closed_loop", "T7")

    def test_pure_chance(self):
        events = load(BIRTHDAY)
        events[5]["body"]["sampling"] = {"temperature": 0.7}
        self.assert_refusal(events, "pure_chance", "T12")

    def test_no_hinge(self):
        self.assert_refusal(load(BIRTHDAY)[:6], "no_hinge", "T10")

    def test_invention(self):
        for prose in ("You hesitate.", "You chose the machine seed [e5]."):
            events = load(BIRTHDAY)
            events[7]["body"] = prose
            self.assert_refusal(events, "invention", "T9")

    def test_frame_and_t5(self):
        self.assert_refusal([], "bad_frame", "T10")
        events = load(FLIGHT)
        next(e for e in events if e["kind"] == "hinge" and e["cites"])["body"]["title"] += "."
        self.assert_refusal(events, "bad_frame", "T10")
        events = load(FLIGHT)
        cfg = deepcopy(CFG)
        graph = json.loads((ROOT / "traces/graph.json").read_bytes())
        graph["11"] = ["11", "11"]
        raw = tulip.jcs(graph)
        cfg["reference_inputs"]["corpus:conte"]["digest"] = "sha256:" + sha256(raw).hexdigest()
        take = next(e["seq"] for e in events if e["kind"] == "choice" and e["body"]["picked"] == "take")
        self.assert_refusal(events[:take + 1], "bad_frame", "T5", cfg, corpora={"corpus:conte": raw})
        events = load(SLICE)
        events[0]["body"]["offered"] = generate.options("1")
        self.assert_refusal(events, "bad_frame", "T5")

    def test_falsification_frame_and_manual_hinges(self):
        events = load(BIRTHDAY)
        events[7]["cites"] = [1]
        self.assert_refusal(events, "invention", "T9")
        events = load(BIRTHDAY)
        events[7]["body"] = events[7]["body"].replace("[e6]", "")
        self.assert_refusal(events, "invention", "T9")
        events = load(SLICE)
        events[-1]["body"] = events[-3]["body"]
        events[-1]["cites"] = events[-3]["cites"]
        events[-2]["body"]["picked"] = "1"
        events[-2]["body"]["offered"] = generate.options("1")
        events[-4]["body"]["offered"] = generate.options("1")
        self.assert_refusal(events, "bad_frame", "T10")
        events = load(FLIGHT)
        events[-1:] = []
        self.assert_refusal(events, "bad_frame", "T10")
        events = load(FLIGHT)
        events[6]["body"]["offered"].pop()
        self.assert_refusal(events, "not_offered", "T4")
        cfg = deepcopy(CFG)
        del cfg["fills"]["corpus:conte"]
        self.assert_refusal(load(FLIGHT), "unpinned", "T1", cfg)
        cfg = deepcopy(CFG)
        cfg["fills"]["corpus:conte"]["text"] = "corpus:cmmp"
        self.assert_refusal(load(FLIGHT), "not_public_domain", "T1", cfg)

    def test_falsification_reflex_provenance_and_bits(self):
        events = load(FLIGHT)
        events[3]["body"]["bits"] = 19
        self.assert_refusal(events, "bad_frame", "T5")
        events = load(FLIGHT)
        events[8]["body"]["bits"] = 1
        self.assert_refusal(events, "bad_frame", "T5")
        events = load(FLIGHT)
        events[8]["body"]["percept"]["node"] = "8"
        self.assert_refusal(events, "stateful", "T13")
        events = load(FLIGHT)
        events[7]["body"] = "You watch the autopilot grow bored of node 11 [e6]."
        self.assert_refusal(events, "invention", "T9")
        events = load(BIRTHDAY)[:3]
        events.append({"seq": 4, "world": "machine", "kind": "reflex", "cites": [3, 1],
                       "body": {"heading": 3, "percept": {"node": "1", "offered": ["first", "second"]},
                                "picked": "first", "bits": 0}})
        self.assert_refusal(events, "unengaged", "T13")

    def test_broken_chain(self):
        self.assert_refusal({"events": load(BIRTHDAY), "root": "0" * 64}, "broken_chain", "T11")


class BoundaryTests(unittest.TestCase):
    def test_meter_is_optional_external_and_validated(self):
        meter = dict(model_id="example", prompt_tokens=100, completion_tokens=3, cpu_wall_ms=1.5,
                     trace_bytes=32, reader_choice_bits=1.585, reflex_count=0)
        self.assertTrue(tulip.validate_meter(meter))
        self.assertTrue(tulip.validate_meter(dict(meter, refusal_cause="retry")))
        for update in (dict(prompt_tokens=True), dict(trace_bytes=-1), dict(cpu_wall_ms=float("nan")),
                       dict(refusal_cause=1), dict(extra=1), dict(model_id="")):
            self.assertFalse(tulip.validate_meter(dict(meter, **update)))
        self.assertFalse(tulip.validate_meter({}))
        events = load(BIRTHDAY)
        self.assertEqual(tulip.replay(dict(events=events, meter=meter), CFG).root, CFG["traces"][BIRTHDAY])

    def test_archive_verified_before_opening(self):
        with TemporaryDirectory() as temp:
            archive = Path(temp) / "nltk.zip"
            dest = Path(temp) / "out"
            with ZipFile(archive, "w") as zipped:
                zipped.writestr("model/model.pickle", b"not a real model")
            with patch("ref.substitute_lexeme_adapter.ZipFile") as zipped:
                for digest in (None, "sha256:" + "0" * 64):
                    with self.subTest(digest=digest), self.assertRaises(tulip.TulipRefusal) as error:
                        verify_and_extract_nltk_archive(archive, digest, dest)
                    self.assertEqual(error.exception.code, "drift")
                zipped.assert_not_called()
                self.assertFalse(dest.exists())
            verify_and_extract_nltk_archive(archive, sha256(archive.read_bytes()).hexdigest(), dest)
            self.assertEqual((dest / "model/model.pickle").read_bytes(), b"not a real model")

    def test_frame_schema_and_og_checksum(self):
        self.assertEqual(CFG["tulip"], 1)
        self.assertEqual(CFG["frame"]["root_empty"], tulip.root_empty)
        self.assertEqual(CFG["frame"]["birthday"], {"min_year": 1900, "max_year": 2026})
        self.assertEqual(set(CFG["autopilot"]["flights"]), set(map(str, range(1, 11))))
        self.assertEqual(set(CFG["traces"]), {p.name for p in (ROOT / "traces").glob("*.jsonl")})
        for name, pin in CFG["reference_inputs"].items():
            self.assertEqual(pin["source_digest"], CFG["corpora"][name]["digest"])
            self.assertEqual(pin["digest"], "sha256:" + sha256((ROOT / pin["path"]).read_bytes()).hexdigest())
        tools = CFG["tools"]["substitute-lexeme"]
        for role in ("tokenizer", "tagger", "lemmatizer"):
            self.assertTrue(tools[role]["url"].endswith("/" + tools[role]["data"]))
            self.assertRegex(tools[role]["digest"], r"^sha256:[0-9a-f]{64}$")
        self.assertTrue(tulip.verify_og_checksum(ROOT / "ooc/tulip.og"))
        with TemporaryDirectory() as temp:
            modified = Path(temp) / "tulip.og"
            modified.write_bytes((ROOT / "ooc/tulip.og").read_bytes() + b"\n")
            self.assertFalse(tulip.verify_og_checksum(modified))
