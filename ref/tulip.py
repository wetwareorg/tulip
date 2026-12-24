"""Offline reference engine. No network, random source, or optional dependencies."""

import ast
from bisect import bisect_left, insort
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from hashlib import sha256
import json
import math
from pathlib import Path
import re


class TulipRefusal(ValueError):
    def __init__(self, code, detail, *, seq=None, predicate=None, field=None):
        super().__init__(detail)
        self.seq, self.code, self.predicate = seq, code, predicate
        self.field, self.detail = field, detail


def _number(value):
    # JCS numbers are binary64, including when a Python input is an integer.
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("JCS requires finite numbers")
    if not value:
        return "0"
    sign = "-" if value < 0 else ""
    mantissa, _, exponent = repr(abs(value)).partition("e")
    whole, _, fraction = mantissa.partition(".")
    digits = whole + fraction
    point = len(whole) + int(exponent or 0)
    trimmed = digits.lstrip("0")
    point -= len(digits) - len(trimmed)
    digits = trimmed.rstrip("0")
    if -5 <= point <= 21:
        if point <= 0:
            return sign + "0." + "0" * -point + digits
        if point >= len(digits):
            return sign + digits + "0" * (point - len(digits))
        return sign + digits[:point] + "." + digits[point:]
    return sign + digits[0] + ("." + digits[1:] if len(digits) > 1 else "") + f"e{point-1:+d}"


def _canonical(value):
    if value is None or isinstance(value, bool):
        return json.dumps(value)
    if isinstance(value, str):
        value.encode("utf-8")  # reject lone surrogates
        return json.dumps(value, ensure_ascii=False)
    if type(value) in (int, float):
        return _number(value)
    if isinstance(value, list):
        return "[" + ",".join(map(_canonical, value)) + "]"
    if isinstance(value, dict) and all(isinstance(k, str) for k in value):
        return "{" + ",".join(
            _canonical(k) + ":" + _canonical(value[k])
            for k in sorted(value, key=lambda key: key.encode("utf-16-be"))
        ) + "}"
    raise TypeError("not a JSON value")


def jcs(value):
    return _canonical(value).encode("utf-8")


def ehash(event):
    return sha256(jcs(event)).hexdigest()


root_empty = sha256(b"tulip/1").hexdigest()


def root_chain(events):
    root = root_empty
    for event in events:
        root = sha256((root + ehash(event)).encode("ascii")).hexdigest()
    return root


def bits_from_outcomes(k):
    if type(k) is not int or k < 1:
        raise ValueError("outcome count must be a positive integer")
    return ((k ** 2000).bit_length() // 2) / 1000


NOUNS = {"NN", "NNS", "NNP", "NNPS"}
PLURALS = {"NNS", "NNPS"}
SONNET_REPAIR = "split poems[7][2] after each comma into three lines (Sonnet 104, verses 3-5)"
REFUSALS = ("not_public_domain", "unpinned", "drift", "ragged", "bad_key",
            "not_offered", "self_choice", "unengaged", "stateful", "closed_loop",
            "pure_chance", "no_hinge", "invention", "bad_frame", "broken_chain")


def _require(condition, code, detail, field, predicate):
    if not condition:
        raise TulipRefusal(code, detail, field=field, predicate=predicate)


def _key(condition, detail):
    _require(condition, "bad_key", detail, "body.key", "T3")


def _digits(s, count, alphabet="0123456789"):
    return isinstance(s, str) and len(s) == count and all(c in alphabet for c in s)


def _birthday(s, bounds):
    _key(_digits(s, 8), "birthday is not mmddyyyy")
    year = int(s[4:])
    _key(bounds["min_year"] <= year <= bounds["max_year"], "birthday outside pinned years")
    try:
        date(year, int(s[:2]), int(s[2:4]))
    except ValueError:
        _key(False, "not a calendar date")
    return str(int(s) ** 2)


@lru_cache(maxsize=16)
def _birthday_size(lo, hi):
    import calendar
    keys = set()
    for year in range(lo, hi + 1):
        for month in range(1, 13):
            for day in range(1, calendar.monthrange(year, month)[1] + 1):
                square = str((month * 1000000 + day * 10000 + year) ** 2)
                if len(square) >= 14:
                    keys.add(square[:14])
    return len(keys)


def derive(skill, method, values, frame_cfg):
    """Derive from recorded values only; a machine seed must be supplied, never sampled."""
    if skill == "combine-lines":
        if method == "age":
            _key(len(values) == 1, "expected one birthday")
            key = _birthday(values[0], frame_cfg["frame"]["birthday"])[:14]
        elif method == "position":
            def millidegrees(s):
                _key(isinstance(s, str) and re.fullmatch(r"[0-9]+(?:\.[0-9]{1,3})?", s),
                     "expected unsigned decimal coordinates at millidegree precision")
                whole, _, fraction = s.partition(".")
                return int(whole) * 1000 + int(fraction.ljust(3, "0"))
            _key(len(values) == 2, "expected latitude and longitude")
            lat, lon = map(millidegrees, values)
            key = str(abs(lat * lon * 100987654321) // 1_000_000)
        elif method == "original":
            _key(len(values) == 1 and values[0] in [str(i) for i in range(1, 11)],
                 "original sonnet must be 1–10")
            key = str(int(values[0]) - 1) * 14
        elif method == "digits":
            _key(all(_digits(d, 1) for d in values), "each verse needs one digit")
            key = "".join(values)
        elif method == "machine":
            _key(len(values) == 1 and isinstance(values[0], str)
                 and re.fullmatch(r"[0-9]+", values[0]), "expected recorded decimal machine seed")
            key = values[0][:14]
        else:
            _key(False, "unknown combine-lines derivation")
        _key(_digits(key, 14), "expected a 14-digit key")
        return key
    if skill == "substitute-lexeme":
        _key(len(values) == 1 and isinstance(values[0], str)
             and re.fullmatch(r"[1-9][0-9]*", values[0]), "expected a positive substitution offset")
        return int(values[0])
    if skill == "traverse-tale":
        graph = _input(frame_cfg, {}, "corpus:conte", shape=True)
        path = ["1"]
        for picked in values:
            path.append(traverse_tale(graph, path[-1], picked))
        return path
    _key(False, "unknown derivation")


def _literal(source, name):
    """Read just the pinned literal, not the surrounding Python 2 program."""
    import io
    import tokenize
    match = re.search(r"^\s*" + re.escape(name) + r"\s*=\s*(\[)", source, re.M)
    if not match:
        raise ValueError(f"missing {name} literal")
    fragment = source[match.start(1):]
    lines = fragment.splitlines(keepends=True)
    depth = 0
    for token in tokenize.generate_tokens(io.StringIO(fragment).readline):
        if token.type == tokenize.OP:
            if token.string == "[":
                depth += 1
            elif token.string == "]":
                depth -= 1
                if not depth:
                    row, col = token.end
                    return ast.literal_eval("".join(lines[:row-1]) + lines[row-1][:col])
    raise ValueError("unterminated literal")


def sonnet_matrix(matrix, repair=None):
    if (repair == SONNET_REPAIR and len(matrix) == 10
            and len(matrix[7]) == 12):
        line = matrix[7][2]
        commas = [m.end() for m in re.finditer(",", line)]
        if len(commas) == 3 and commas[-1] == len(line):
            a, b = commas[:2]
            row = matrix[7][:2] + [line[:a], line[a:b].strip(), line[b:].strip()] + matrix[7][3:]
            matrix = matrix[:7] + [row] + matrix[8:]
    _require(len(matrix) == 10 and all(len(row) == 14 for row in matrix),
             "ragged", "sonnet matrix is not 10 × 14 after its pinned repair", "body.constraint.corpus", "T2")
    return matrix


def combine_lines(matrix, key):
    matrix = sonnet_matrix(matrix)
    _key(_digits(key, 14), "expected a 14-digit key")
    return "\n".join(matrix[int(digit)][i] for i, digit in enumerate(key))


def substitute_lexeme(source, spans, lexicon, n):
    """Spans are original offsets plus the pinned tag/lemma/plural outputs."""
    entries = sorted(set(lexicon))
    _key(type(n) is int and 1 <= n < len(entries), "offset outside the lexicon")
    parts, clamped, cursor = [], [], 0
    for i, token in enumerate(spans):
        start, end = token["start"], token["end"]
        _require(cursor <= start < end <= len(source), "drift", "invalid token offsets", "tokens", "T8")
        parts.append(source[cursor:start])
        raw = source[start:end]
        word = raw.lower() if raw.isalpha() else raw
        if raw.isalpha() and token["tag"] in NOUNS:
            plural = token["tag"] in PLURALS
            base = token["lemma"] if plural else word
            idx = bisect_left(entries, base)
            if idx == len(entries) or entries[idx] != base:
                insort(entries, base)
            target = idx + n
            if target >= len(entries):
                clamped.append(i)
            word = entries[min(target, len(entries) - 1)]
            if plural:
                word = token["plurals"][word]
        parts.append(word)
        cursor = end
    parts.append(source[cursor:])
    return "".join(parts), clamped


def fly_autopilot(heading, percept):
    _key(_digits(heading, 19, "01"), "heading must be 19 binary digits")
    _require(isinstance(percept, dict) and set(percept) == {"node", "offered"},
             "stateful", "percept must contain only node and offered", "body.percept", "T13")
    node, options = percept["node"], percept["offered"]
    _require(node in [str(i) for i in range(1, 20)] and options == ["first", "second"],
             "unengaged", "not a flyable tale hinge", "body.percept", "T13")
    return options[int(heading[int(node) - 1])]


def traverse_tale(graph, node, picked):
    _key(node in graph and picked in ("first", "second"), "not a tale edge")
    return graph[node][picked == "second"]


def _genesis(raw):
    verse = " ".join(raw.split("The First Book of Moses:  Called Genesis", 1)[1].split())
    return {str(i): re.search(rf"(?<!\S)1:{i} (.*?)(?= \d+:\d+ )", verse)[1]
            for i in range(1, 22)}


def _input(cfg, corpora, name, *, shape=False):
    pin = cfg["corpora"].get(name)
    _require(pin is not None, "unpinned", f"no pin for {name}", "body.constraint.corpus", "T1")
    status = pin["status"]
    _require(
        (status == "admit" and pin["licence"] == "public-domain")
        or (shape and status == "structure-only"),
        "not_public_domain", f"{name} is not admitted for this use", "body.constraint.corpus", "T1",
    )
    local = cfg.get("reference_inputs", {}).get(name)
    raw = corpora.get(name)
    if raw is None and (local or pin.get("url") == "traces/lexicon.json"):
        path = (local or {"path": pin["url"]})["path"]
        try:
            raw = (Path(__file__).resolve().parents[1] / path).read_bytes()
        except OSError:
            pass
    _require(isinstance(raw, bytes), "drift", f"no pinned bytes for {name}", "body.constraint.corpus", "T1")
    digest = "sha256:" + sha256(raw).hexdigest()
    if local and digest == local["digest"]:
        _require(local["source_digest"] == pin["digest"], "drift", f"source pin changed for {name}",
                 "body.constraint.corpus", "T1")
        return json.loads(raw)
    _require(status == "admit" and digest == pin["digest"], "drift",
             f"digest mismatch for {name}", "body.constraint.corpus", "T1")
    raw = raw.decode("utf-8-sig")
    if pin.get("field") == "Corpus.poems":
        return _literal(raw, "poems")
    if name == "corpus:kjv":
        return _genesis(raw)
    if pin["shape"] == "lexicon" and pin["url"].endswith(".json"):
        return json.loads(raw)
    return raw


def engine(constraint, key, frame_cfg, corpora=None):
    """Return the deterministic text and any clamped token indices."""
    return _render(constraint, key, frame_cfg, corpora or {})


def _render(constraint, key, cfg, corpora):
    skill = constraint["skill"]
    corpus = constraint["corpus"]
    data = _input(cfg, corpora, corpus, shape=skill == "traverse-tale")
    if skill == "combine-lines":
        matrix = sonnet_matrix(data, cfg["corpora"][corpus].get("repair"))
        return combine_lines(matrix, key), []
    if skill == "traverse-tale":
        fill = cfg["fills"][corpus]["text"]
        verses = _input(cfg, corpora, fill)
        _key(key and all(node in verses for node in key), "invalid tale path")
        return verses[key[-1]], []
    if skill == "substitute-lexeme":
        lexicon = constraint["params"]["lexicon"]
        words = _input(cfg, corpora, lexicon)
        _require(isinstance(data, dict) and isinstance(words, list), "drift",
                 "substitution requires pinned token and lexicon artifacts", "body.constraint", "T8")
        return substitute_lexeme(data["source"], data["tokens"], words, key)
    _key(False, "unknown Engine skill")


@dataclass(frozen=True)
class ReplayResult:
    root: str | None
    seq: int | None = None
    code: str | None = None
    predicate: str | None = None
    field: str | None = None
    detail: str | None = None

    @property
    def ok(self):
        return self.code is None


def _ids(offer):
    return [option["id"] for option in offer] if isinstance(offer, list) else []


def _chapter(template, refs):
    return template.format(*[f"[e{seq}]" for seq in refs])


CHAPTERS = {
    "opening": "You see the options {}.",
    "next": "You read the incipit {} and see the next options {}.",
    "closing_text": "You finish with the incipit {}.",
    "closing_stop": "You close the book {}.",
}


def chapter_text(kind, refs):
    return _chapter(CHAPTERS[kind], refs)


def _valid_chapter(body, cited):
    kinds = tuple(e["kind"] for e in cited)
    forms = {("hinge",): "opening", ("text", "hinge"): "next",
             ("text",): "closing_text"}
    form = forms.get(kinds)
    if kinds == ("choice",) and cited[0]["body"].get("picked") == "stop":
        form = "closing_stop"
    return form and body == chapter_text(form, [e["seq"] for e in cited])


class _Replay:
    def __init__(self, cfg, corpora):
        self.cfg, self.corpora = cfg, corpora
        self.events, self.errors, self.keys = {}, [], {}
        self.invalid_decisions = set()
        self.node_path = []
        self.path_blocked = False
        self.heading = None
        self.hinge = None
        self.answered = set()
        self.last_text = None
        self.edge = False
        self.incipits = 0
        self.chapters = []
        self.titles = []

    def fail(self, seq, code, pred, field, detail):
        self.errors.append(TulipRefusal(code, detail, seq=seq, predicate=pred, field=field))

    def check(self, condition, e, code, pred, field, detail):
        if not condition:
            self.fail(e["seq"], code, pred, field, detail)
        return condition

    def graph(self):
        return _input(self.cfg, self.corpora, "corpus:conte", shape=True)

    def advance(self, node, picked):
        if self.node_path and node == self.node_path[-1] and picked in ("first", "second"):
            self.node_path.append(traverse_tale(self.graph(), node, picked))

    def choice(self, e, b, cited):
        ck = lambda cond, code, pred, field, detail: self.check(cond, e, code, pred, field, detail)
        ck(e["world"] == "human", "self_choice", "T4", "world", "choice did not come from Reader world")
        ck(not b.get("actor") or b["actor"] == "reader", "self_choice", "T4", "body.actor",
           "choice declares a non-Reader actor")
        parent = cited[0] if len(cited) == 1 else None
        h = parent["body"] if parent and parent["kind"] == "hinge" else {}
        offer, picked = b.get("offered", h.get("offered")), b.get("picked")
        node = h.get("node")
        parent_pick = parent["body"].get("picked") if parent and parent["kind"] == "choice" else None
        count = None
        engagement = picked == "autopilot" or parent_pick == "autopilot"
        invalid_entry = engagement and ((picked == "autopilot" and node != "1")
                                        or (parent_pick == "autopilot" and
                                            (self.hinge is None or self.hinge["body"].get("node") != "1")))
        ck(not invalid_entry, "unengaged", "T13", "body.picked", "engagement must occur at tale node 1")
        if isinstance(offer, list):
            ids = _ids(offer)
            ck(bool(ids) and len(ids) == len(set(ids)), "not_offered", "T4", "body.offered",
               "options must have distinct IDs")
            if h and picked != "take":
                ck(offer == h["offered"], "not_offered", "T4", "body.offered", "offer differs from hinge")
            ck(picked in ids or invalid_entry, "not_offered", "T4", "body.picked", "pick not offered")
            if isinstance(node, str) and picked in ("first", "second"):
                targets = self.graph().get(node)
                ck(ids == ["first", "second"], "not_offered", "T4", "body.offered", "invalid tale options")
                if targets:
                    count = len(set(targets))
            if count is None:
                count = len(set(ids))
        elif isinstance(offer, dict) and parent_pick:
            count = offer.get("size")
            if parent_pick == "age":
                bounds = self.cfg["frame"]["birthday"]
                square = _birthday(picked, bounds)
                _key(len(square) >= 14, "birthday has a short square")
                count = _birthday_size(bounds["min_year"], bounds["max_year"])
                domain = f'mmddyyyy, {bounds["min_year"]}-{bounds["max_year"]}, 14-digit square'
                ck(offer == {"domain": domain, "size": count}, "not_offered", "T4",
                   "body.offered", "birthday offer does not match the pinned domain")
            elif parent_pick == "autopilot":
                autopilot = self.cfg["autopilot"]
                _key(_digits(picked, 19, "01"), "invalid heading")
                ck(offer == {k: autopilot["heading"][k] for k in ("domain", "size")},
                   "not_offered", "T4", "body.offered", "heading offer does not match pin")
                count = autopilot["flights"].get(str(self.cfg["frame"]["max_incipits"] - self.incipits))
                if not invalid_entry and self.hinge["seq"] in parent["cites"]:
                    self.heading = e
                    self.node_path = ["1"]
                    self.path_blocked = False
            elif parent_pick == "position":
                _key(isinstance(picked, str), "expected recorded coordinates")
                derive("combine-lines", "position", picked.split(","), self.cfg)
            else:
                ck(False, "not_offered", "T4", "body.offered", "unrecognized finite domain")
        else:
            ck(invalid_entry, "not_offered", "T4", "body.offered", "choice lacks a valid offer")
        if count is not None and type(count) is int and count > 0:
            ck(type(b.get("bits")) in (int, float) and b["bits"] == bits_from_outcomes(count),
               "bad_frame", "T5", "body.bits", "incorrect rounded choice bits")
        elif not invalid_entry:
            ck(False, "not_offered", "T4", "body.offered", "missing positive outcome count")
        if invalid_entry:
            self.invalid_decisions.add(e["seq"])
            self.path_blocked = True
        if picked == "take":
            ck(self.heading is not None and self.hinge is not None and
               e["cites"] == [self.heading["seq"], self.hinge["seq"]] and
               _ids(offer) == self.cfg["autopilot"]["control"],
               "unengaged", "T13", "body.picked", "take requires an active heading and its control offer")
            self.heading = None
        elif h:
            ck(parent == self.hinge and parent["seq"] not in self.answered,
               "not_offered", "T4", "cites", "choice does not answer the current unanswered hinge")
            self.answered.add(parent["seq"])
            if picked == "tale":
                self.node_path = ["1"]
                self.path_blocked = False
            if picked in ("first", "second"):
                self.heading = None
                self.advance(node, picked)
        elif parent is None and picked != "take":
            ck(False, "not_offered", "T4", "cites", "choice does not cite its offer")
        self.edge = True

    def reflex(self, e, b):
        h = self.hinge
        if not self.check(
            self.heading is not None and h is not None and h["seq"] not in self.answered
            and h["body"].get("node") in self.graph()
            and "traverse-tale" in self.cfg["autopilot"]["envelope"]
            and _ids(h["body"]["offered"]) == ["first", "second"]
            and e["cites"] == [self.heading["seq"], h["seq"]]
            and b.get("heading") == self.heading["seq"],
            e, "unengaged", "T13", "cites", "no heading in force at this unanswered tale hinge",
        ):
            self.invalid_decisions.add(e["seq"])
            self.path_blocked = True
            return
        percept = {"node": h["body"]["node"], "offered": _ids(h["body"]["offered"])}
        picked = fly_autopilot(self.heading["body"]["picked"], percept)
        if self.check(b.get("percept") == percept and b.get("picked") == picked and e["world"] == "machine",
                      e, "stateful", "T13", "body.percept", "reflex differs from its fixed table"):
            self.advance(percept["node"], picked)
            self.answered.add(h["seq"])
            self.edge = True
        else:
            self.invalid_decisions.add(e["seq"])
            self.path_blocked = True
        self.check(type(b.get("bits")) in (int, float) and b["bits"] == 0, e, "bad_frame",
                   "T5", "body.bits", "reflex must carry zero bits")

    def key(self, e, b, cited):
        skill, seed = b["skill"], b["seed"]
        method = b.get("derivation")
        if (skill == "traverse-tale" and self.path_blocked
                or any(c["seq"] in self.invalid_decisions for c in cited)):
            self.keys[e["seq"]] = (skill, None)
            return
        random = seed == "machine"
        explained = ((random and skill == "combine-lines" and method == "machine"
                      and isinstance(b.get("machine_seed"), str))
                     or (seed == "reader" and bool(cited)
                         and all(c["kind"] in ("choice", "reflex") for c in cited)))
        if not self.check(explained, e, "pure_chance", "T6", "cites", "key has no declared source"):
            return
        picks = [c["body"]["picked"] for c in cited]
        if skill == "traverse-tale":
            result = self.node_path.copy()
            _key(bool(result), "no tale path in force")
            _key(b.get("path") == result, "key does not follow the offered tale edges")
        else:
            if random:
                values = [b["machine_seed"]]
            elif skill == "combine-lines":
                self.check(bool(picks) and picks[0] == method and method != "machine",
                           e, "pure_chance", "T12", "cites", "derivation was not chosen")
                values = picks[1:]
                if method == "position" and len(values) == 1:
                    values = values[0].split(",")
                if method == "digits":
                    for c in cited[1:]:
                        offer = c["body"].get("offered")
                        if offer is None and len(c["cites"]) == 1:
                            offer = self.events[c["cites"][0]]["body"].get("offered")
                        self.check(set(_ids(offer)) == set("0123456789"), e,
                                   "not_offered", "T4", "cites", "all ten verse rows must be offered")
            else:
                values = picks[-1:]
            result = derive(skill, method, values, self.cfg)
            _key(b.get("k") == result, "recorded key differs from derivation")
        self.keys[e["seq"]] = (skill, result)

    def text(self, e, b, cited):
        constraint = b["constraint"]
        corpus = constraint["corpus"]
        skill = constraint["skill"]
        lexicon = constraint.get("params", {}).get("lexicon")
        if isinstance(corpus, int) or isinstance(lexicon, int):
            _require(self.edge, "closed_loop", "text fed back without a choice", "body.constraint", "T7")
        inputs = [(corpus, skill == "traverse-tale")]
        if skill == "substitute-lexeme":
            inputs.append((lexicon, False))
        if skill == "traverse-tale":
            fill = self.cfg["fills"].get(corpus)
            self.check(fill is not None, e, "unpinned", "T1", "body.constraint.corpus",
                       "no pinned fill for the graph")
            if fill:
                inputs.append((fill["text"], False))
        blocked = skill == "traverse-tale" and not fill
        for name, shape in inputs:
            try:
                data = _input(self.cfg, self.corpora, name, shape=shape)
                if skill == "combine-lines":
                    sonnet_matrix(data, self.cfg["corpora"][name].get("repair"))
            except TulipRefusal as error:
                error.seq = e["seq"]
                blocked = True
                self.errors.append(error)
        key = self.keys.get(e["cites"][0]) if len(e["cites"]) == 1 else None
        self.check(self.last_text is None or self.edge, e, "closed_loop", "T7", "cites",
                   "two texts without a choice or an engaged reflex")
        self.check(not b.get("sampling"), e, "pure_chance", "T12", "body.sampling", "undeclared sampling")
        if self.check(key is not None and key[0] == skill, e, "pure_chance", "T6", "cites",
                      "text does not cite a derived key") and not blocked and key[1] is not None:
            self.check(b.get("key") == key[1], e, "bad_key", "T3", "body.key", "text key differs from cited key")
            output, clamped = engine(constraint, key[1], self.cfg, self.corpora)
            self.check(b.get("text") == output and b.get("clamped", []) == clamped,
                       e, "drift", "T8", "body.text", "text bytes or clamp indices differ from replay")
        self.last_text = e
        self.edge = False
        self.incipits += 1
        self.chapters.append(e)

    def event(self, e):
        kind, b = e["kind"], e["body"]
        cited = [self.events[i] for i in e["cites"] if i in self.events]
        self.check(len(cited) == len(e["cites"]), e, "broken_chain", "T11", "cites", "invalid forward or missing citation")
        if kind == "hinge":
            if cited and cited[0]["kind"] == "text":
                self.titles.append((e, b.get("title")))
                text = cited[0]["body"]
                if (text["constraint"]["skill"] == "traverse-tale"
                        and isinstance(text.get("key"), list) and text["key"]
                        and text["key"][-1] not in ("20", "21")):
                    self.check(b.get("node") == text["key"][-1]
                               and _ids(b.get("offered")) == ["first", "second"],
                               e, "not_offered", "T4", "body.offered", "hinge does not show both edges of the current node")
            self.hinge = e
        elif kind == "choice":
            self.choice(e, b, cited)
        elif kind == "reflex":
            self.reflex(e, b)
        elif kind == "key":
            self.key(e, b, cited)
        elif kind == "text":
            self.text(e, b, cited)
        elif kind == "chapter":
            self.chapters.append(e)
            self.check(_valid_chapter(b, cited), e, "invention", "T9", "body",
                       "not supported by the cited events in the reference chapter grammar")
            self.check(e["world"] == "frame" and len(b.split()) <= self.cfg["frame"]["max_chapter_words"],
                       e, "bad_frame", "T10", "body", "chapter violates frame world or length bound")
        else:
            self.fail(e["seq"], "bad_frame", "T10", "kind", "unknown event kind")

    def finish(self):
        texts_with_hinge = {ref for e in self.events.values() if e["kind"] == "hinge" for ref in e["cites"]}
        for previous, current in zip([None] + self.chapters, self.chapters):
            if previous is None or current["kind"] == previous["kind"]:
                stop = previous is not None and current is self.chapters[-1] and current["kind"] == "chapter" and any(
                    e["kind"] == "choice" and e["body"].get("picked") == "stop"
                    for i, e in self.events.items() if previous["seq"] < i < current["seq"]
                )
                self.check(stop or (previous is None and current["kind"] == "chapter"),
                           current, "bad_frame", "T10", "kind", "chapters must alternate, frame first")
        for e in self.chapters:
            if e["kind"] == "text":
                b = e["body"]
                terminal = (b["constraint"]["skill"] == "traverse-tale"
                            and isinstance(b.get("key"), list) and b["key"]
                            and b["key"][-1] in ("20", "21"))
                self.check(terminal or e["seq"] in texts_with_hinge, e, "no_hinge", "T10",
                           "cites", "nonterminal incipit lacks a hinge")
        for i, (e, title) in enumerate(self.titles):
            self.check(isinstance(title, str) and bool(title) and
                       (i == len(self.titles) - 1 or not title.endswith((".", "?", "!"))),
                       e, "bad_frame", "T10", "body.title", "hinge titles terminate before the last incipit")
        if not self.chapters or self.chapters[-1]["kind"] != "chapter" or self.incipits > self.cfg["frame"]["max_incipits"]:
            self.fail(max(self.events, default=None), "bad_frame", "T10", "kind",
                      "a finished trace must end in a frame chapter within the incipit limit")
        elif self.chapters[-1]["seq"] != max(self.events):
            self.fail(max(self.events), "bad_frame", "T10", "kind", "events follow the closing chapter")
        else:
            last = self.chapters[-1]
            source = self.events.get(last["cites"][0], {}) if last["cites"] else {}
            body = source.get("body", {})
            stop = source.get("kind") == "choice" and body.get("picked") == "stop"
            terminal = (source.get("kind") == "text" and isinstance(body.get("key"), list)
                        and body["key"] and body["key"][-1] in ("20", "21"))
            self.check(stop or terminal or self.incipits == self.cfg["frame"]["max_incipits"],
                       last, "bad_frame", "T10", "cites", "frame did not close at stop, a terminal or the limit")


def replay(trace, frame_cfg, corpora=None):
    """Return the first refusal in contract order, then earliest event within that code.

    A trace can supply {"events": [...], "root": "..."} to check a recorded root.
    Optional corpora maps corpus IDs to raw pinned bytes.
    """
    state = _Replay(frame_cfg, corpora or {})
    expected = trace.get("root") if isinstance(trace, dict) else None
    events = list(trace["events"] if isinstance(trace, dict) else trace)
    for i, e in enumerate(events, 1):
        if not isinstance(e, dict) or type(e.get("seq")) is not int or e["seq"] != i:
            state.fail(i, "broken_chain", "T11", "seq", "events must be consecutively numbered")
            continue
        try:
            state.event(e)
        except TulipRefusal as error:
            error.seq = i
            state.errors.append(error)
        except (TypeError, KeyError, ValueError, AttributeError, IndexError, OSError) as error:
            state.fail(i, "bad_frame", "T10", "body", f"invalid event or input: {error}")
        else:
            state.events[i] = e
    try:
        state.finish()
    except (TypeError, KeyError, AttributeError, IndexError) as error:
        state.fail(None, "bad_frame", "T10", "body", f"invalid frame: {error}")
    try:
        root = root_chain(events)
    except (TypeError, ValueError, OverflowError):
        root = None
    if root is None or frame_cfg["frame"]["root_empty"] != root_empty or (expected is not None and root != expected):
        state.fail(len(events) or None, "broken_chain", "T11", "root", "trace root does not match")
    if state.errors:
        error = min(state.errors, key=lambda e: (REFUSALS.index(e.code), e.seq or 0))
        return ReplayResult(None, error.seq, error.code, error.predicate, error.field, error.detail)
    return ReplayResult(root)


def validate_meter(meter):
    if not isinstance(meter, dict):
        return False
    integers = {"prompt_tokens", "completion_tokens", "trace_bytes", "reflex_count"}
    numbers = {"cpu_wall_ms", "reader_choice_bits"}
    required = integers | numbers | {"model_id"}
    return (
        required <= meter.keys() <= required | {"refusal_cause"}
        and isinstance(meter["model_id"], str) and bool(meter["model_id"])
        and all(type(meter[k]) is int and meter[k] >= 0 for k in integers)
        and all(type(meter[k]) in (int, float) and meter[k] >= 0
                and (type(meter[k]) is int or math.isfinite(meter[k])) for k in numbers)
        and ("refusal_cause" not in meter or isinstance(meter["refusal_cause"], str))
    )


def verify_og_checksum(og_path):
    lines = Path(og_path).read_bytes().splitlines(keepends=True)
    prefix = b"checksum: sha256:"
    checks = [line for line in lines if line.startswith(b"checksum:")]
    return len(checks) == 1 and checks[0].rstrip(b"\r\n") == (
        prefix + sha256(b"".join(line for line in lines if line not in checks)).hexdigest().encode("ascii")
    )
