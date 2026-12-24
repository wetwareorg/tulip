# `substitute-lexeme` — S+n

`type: resource.procedure` · `spec: agent.skill` · subordinate to `docs/follow-agent-contract.md`, which governs on any conflict.

Replace every noun of a text with the noun `n` places later in a sorted lexicon. This is Jean Lescure's S+7, generalised to any offset and any admitted lexicon, as in `Annex2/S7_generator.py` of the `$source`. The Reader picks `n` and the lexicon; the Engine does the rest.

## Specification

```json { type: notebook.cell }
{
  "id": "skills/substitute-lexeme.md",
  "type": "resource.procedure",
  "role": "algebra: shift each noun by a fixed offset in a lexicon",
  "reads": ["text corpus pin", "lexicon corpus pin", "offset choice"],
  "writes": ["one text event"],
  "must": ["pinned tagger", "codepoint order", "clamp at the end", "nouns only"],
  "check": ["T1", "T3", "T6", "T8"]
}
```

## Graph

- ← [../docs/follow-agent-contract.md](../docs/follow-agent-contract.md)
- ← [../docs/pin-sources.md](../docs/pin-sources.md)
- → [../systems/compose-frame.md](../systems/compose-frame.md)

## Indications

- A hinge that offers the Reader an author to read through (the lexicon) and a distance to travel (`n`).
- A second pass over another skill's output, to make a familiar text strange.

## Contraindications

- Do not use a refused or structure-only corpus as text or lexicon (`not_public_domain`).
- Do not let the tagger vary between runs; an unpinned tagger breaks T8 (`drift`).
- Refuse a tool-data digest mismatch as `drift`.
- Do not substitute verbs, adjectives or names chosen by taste. The rule picks the words, not the agent (`pure_chance`).

## Algorithm

### Variables

```toml { type: notebook.cell }
objective = "a text in which only nouns moved, each by exactly n"

[independent]
lexicon = "corpus id, picked by the Reader from the offered admitted lexicons"
n = "integer offset, picked by the Reader; the source asks 'For an S+n, what would you like n to be?'"

[dependent]
text = "the substituted text"

[controlled]
source = "text corpus pin"
tagger = "frame.json tools.substitute-lexeme; nltk 3.8.1 pos_tag with averaged_perceptron_tagger, sha256:e1f13cf2532daadfd6f3bc481a49859f0b8ea6432ccdcd83e6a49a5f19008de9"
order = "Unicode codepoint order, as Python sorted(set(...))"
```

### Process

```text { type: notebook.cell }
W := word_tokenize(lexicon text), sorted with key=str.lower        # S7_generator.py tags this sorted list, not running prose
L := sorted(set(w for w, t in pos_tag(W) if t in {NN, NNS, NNP, NNPS}))   # codepoint order, case kept
T := [w.lower() for w in word_tokenize(source text) if w.isalpha()]       # exactly what the source tags
lemma(w) := WordNetLemmatizer().lemmatize(w) if that lemma ends with 'e', else PorterStemmer().stem(w)  # S7_generator.py line 49
plural(w) := inflect.engine().plural(w)
for each (w, tag(w)) in pos_tag(T), in order:
    if tag(w) in {NN, NNP}:     add w to L (keep sorted);   emit L[min(idx(w) + n, |L| − 1)]
    if tag(w) in {NNS, NNPS}:   add lemma(w) to L;          emit plural(L[min(idx(lemma) + n, |L| − 1)])
    otherwise:                   emit w
```

- The source adds each text noun to the lexicon before shifting, so a noun always has an index. tulip keeps this.
- The source clamps at the last entry instead of wrapping round. When a shift would pass the last entry, tulip records the noun's zero-based index in `word_tokenize(source text)` in the `text` event's `clamped` list, because a clamped noun is a selection made by the rule, not by `n`.
- The source tags the lexicon one word at a time out of a case-insensitive sort, and tags the text only after lower-casing it and dropping non-alphabetic tokens. Both inputs change the tags, so tulip tags exactly `W` and `T`; tagging the running text instead breaks T8 (`drift`).
- The source prints one lower-case word per line and loses the rest. tulip emits the `T` words in lower case at their places in the source text and restores the dropped non-alphabetic tokens and the whitespace between tokens unchanged, so punctuation and line breaks survive.
- The source accepts any integer `n`; a negative `n` can make `word_index + n` negative, which Python reads from the end of the lexicon. tulip refuses `n < 1` (`bad_key`).
- Lexicon option 5 of the source, `/usr/share/dict/words`, is whatever file the host has; it is not a corpus at the pin and is refused (`unpinned`). Option 2 opens `King_James_Bible.txt`, which is not in the repository; the file at the pin is `King_James_Bible copy.txt`, pinned as `corpus:kjv`.
- Key space: `1 ≤ n < |L|`. Offered offsets use the choice-bit rule in contract §2; the classic offer is the single value 7, worth 0 bits.

## Citations

| Pin | Supports |
|---|---|
| [`Annex2/S7_generator.py` at `ef9ef32`](https://github.com/Princeton-CDH/digital-oulipo/blob/ef9ef320457837df8028188117a8568a56f796bb/Annex2/S7_generator.py) | lexicon build, offset, clamp, plural handling |
| [S+7, Oulipo](https://oulipo.net) | Lescure's method |
| [NLTK `pos_tag`](https://www.nltk.org/api/nltk.tag.html) | the source's tagger |

## Falsification

| Challenge | Failure signal |
|---|---|
| Run twice with different tagger models | T8, `drift` |
| Use tool data whose digest differs from frame.json | `drift` |
| Pick `n = 0`, `n < 0` or `n ≥ \|L\|` | `bad_key` |
| Tag the running source text instead of `T` | T8, `drift` |
| Use `/usr/share/dict/words` as lexicon | `unpinned` |
| Use `corpus:montypython` as lexicon | `not_public_domain` |
| Report 1 bit when only `n = 7` was offered | T5 |

## Licence

MIT, see `LICENSE`.
