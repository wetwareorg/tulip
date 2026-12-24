"""Regenerate the three checked-in reference examples with python -m traces.generate."""

import json
from pathlib import Path

from ref.tulip import bits_from_outcomes, chapter_text, derive, engine, fly_autopilot, jcs, root_chain


ROOT = Path(__file__).resolve().parents[1]


def options(*ids):
    return [{"id": item, "label": item} for item in ids]


class Trace:
    def __init__(self, cfg, ids, node=None):
        self.cfg = cfg
        self.events = []
        self.hinge = self.add("hinge", {"offered": options(*ids), **({"node": node} if node else {})})
        self.chapter("opening", self.hinge)

    def add(self, kind, body, *cites):
        seq = len(self.events) + 1
        world = {"choice": "human", "chapter": "frame"}.get(kind, "machine")
        self.events.append({"seq": seq, "world": world, "kind": kind, "body": body, "cites": list(cites)})
        return seq

    def chapter(self, kind, *cites):
        self.add("chapter", chapter_text(kind, cites), *cites)

    def choice(self, value, count, cite=None, offer=None):
        body = {"picked": value, "bits": bits_from_outcomes(count)}
        if offer is not None:
            body["offered"] = offer
        return self.add("choice", body, cite or self.hinge)

    def incipit(self, constraint, key, key_event, *, title=None, node=None, ids=()):
        text, clamped = engine(constraint, key, self.cfg)
        body = {"constraint": constraint, "key": key, "text": text}
        if clamped:
            body["clamped"] = clamped
        text_event = self.add("text", body, key_event)
        if title is None:
            self.chapter("closing_text", text_event)
        else:
            body = {"title": title, "offered": options(*ids)}
            if node:
                body["node"] = node
            self.hinge = self.add("hinge", body, text_event)
            self.chapter("next", text_event, self.hinge)

    def stop(self):
        self.chapter("closing_stop", self.choice("stop", 1))


def birthday(cfg):
    t = Trace(cfg, ("age", "machine", "stop"))
    first = t.choice("age", 3)
    value = "11251966"
    offer = {"domain": "mmddyyyy, 1900-2026, 14-digit square", "size": 36830}
    selected = t.choice(value, 36830, first, offer)
    skill = "combine-lines"
    k = derive(skill, "age", [value], cfg)
    key = t.add("key", {"skill": skill, "seed": "reader", "derivation": "age", "k": k}, first, selected)
    t.incipit({"skill": skill, "corpus": "corpus:shakespeare-sonnets", "params": {}}, k, key,
              title="Given the day you were born.", ids=("stop",))
    t.stop()
    return t.events


def flight(cfg):
    t = Trace(cfg, ("tale", "autopilot", "stop"), "1")
    first = t.choice("autopilot", 3)
    pin = cfg["autopilot"]["heading"]
    heading = pin["presets"]["first"]
    heading_seq = t.choice(heading, 83, first, {k: pin[k] for k in ("domain", "size")})
    skill = "traverse-tale"
    titles = (
        "If you take your hands from the page,",
        "the book goes on",
        "by a table you wrote",
        "before you knew the way,",
        "and it answers each fork",
        "the same each time it comes,",
        "round and round one verse,",
        "until you take it back",
        "and choose where it ends.",
    )
    choices = []
    cause = heading_seq
    for i in range(10):
        path = derive(skill, None, choices, cfg)
        node = path[-1]
        key = t.add("key", {"skill": skill, "seed": "reader", "path": path}, cause)
        t.incipit({"skill": skill, "corpus": "corpus:conte", "params": {}}, path, key,
                  title=titles[i] if i < 9 else None, node=node, ids=("first", "second"))
        if i == 9:
            break
        if i < 6:
            percept = {"node": node, "offered": ["first", "second"]}
            picked = fly_autopilot(heading, percept)
            cause = t.add("reflex", {"heading": heading_seq, "percept": percept,
                                     "picked": picked, "bits": 0}, heading_seq, t.hinge)
        else:
            if i == 6:
                t.add("choice", {"picked": "take", "bits": 1, "offered": options("hold", "take")},
                      heading_seq, t.hinge)
            picked = ("second", "first", "second")[i - 6]
            cause = t.choice(picked, 2)
        choices.append(picked)
    return t.events


def substitution(cfg):
    t = Trace(cfg, ("1", "stop"))
    selected = t.choice("1", 2)
    skill = "substitute-lexeme"
    k = derive(skill, None, ["1"], cfg)
    key = t.add("key", {"skill": skill, "seed": "reader", "k": k}, selected)
    t.incipit({"skill": skill, "corpus": "corpus:raven",
               "params": {"lexicon": "corpus:reference-lexicon"}}, k, key,
              title="You keep the punctuation.", ids=("stop",))
    t.stop()
    return t.events


if __name__ == "__main__":
    cfg = json.loads((ROOT / "frame.json").read_bytes())
    for name, maker in (("combine-lines-birthday", birthday), ("fly-autopilot-flight", flight),
                        ("substitute-lexeme-slice", substitution)):
        filename = name + ".jsonl"
        events = maker(cfg)
        (ROOT / "traces" / filename).write_bytes(b"".join(jcs(e) + b"\n" for e in events))
        print(filename, root_chain(events))
