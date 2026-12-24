> **Active as `[tools]narrative`.** Tulip's core is offline and local-only. [MCHU-124](https://linear.app/wetwarehq/issue/MCHU-124/coreprinciples) is a read-only principles constraint. The MIT license stays in place pending operator sign-off on any change.

# tulip 🌷

**A cybernetic writing engine: a person chooses, a machine follows rules, and the book counts who did what.**

> tulip is academic and literary research material. Its texts are built from cited public-domain sources and are not a licence to reproduce any copyrighted work. (Full text: [`DISCLAIMER`](DISCLAIMER).)

## What is this?

tulip is a set of documents that tell an AI agent how to write a book *with* a person, under strict rules, so that afterwards you can see exactly which parts came from the person and which came from the machine.

It is a **specbase** with an offline reference implementation, not a hosted app. An agent reads these files and follows them.

## Quick start

From the repository root, run the test suite with Python 3.12. The golden traces replay offline without optional dependencies:

```sh
python3 -m unittest discover -s tests -v
```

## The idea: one narrow edge

Picture two worlds with a thin wall between them.

- **The human world.** You, the Reader. You make choices: a number, a date, a fork in a story.
- **The machine world.** The Engine. It applies a fixed rule to a fixed text. It never picks anything by itself, and it never makes things up.

The only thing allowed through the wall is **your choice**. Every word in the result is there either because you chose it or because a rule put it there. Each choice is measured in **bits**, so the book can tell you exactly how much of it was yours. A choice between two options that lead to the same place is worth 0 bits, and the book will say so.

This is a **feedback loop**: you choose, the machine writes, you read and choose again. The loop must pass through you every time; the machine is never allowed to feed its own output back to itself.

## Where the rules come from

tulip takes its machinery from the [Digital Oulipo](https://github.com/Princeton-CDH/digital-oulipo) project at Princeton, which turned three famous procedures of the [Oulipo](https://oulipo.net) (a French workshop of writers and mathematicians) into programs:

| Procedure | Who | What it does | tulip file |
|---|---|---|---|
| **S+7** | Jean Lescure | Replace every noun with the noun seven entries later in a dictionary. | [`skills/substitute-lexeme.md`](skills/substitute-lexeme.md) |
| **A hundred thousand billion poems** | Raymond Queneau | Ten sonnets; pick any line from any sonnet, line by line. That makes 10^14 poems. | [`skills/combine-lines.md`](skills/combine-lines.md) |
| **A tale your way** | Raymond Queneau | A short story as a map of yes/no choices. | [`skills/traverse-tale.md`](skills/traverse-tale.md) |

tulip uses only public-domain texts (Shakespeare, Poe, Melville, the King James Bible and others). Queneau's own poems and story are still under copyright, so tulip uses only their *shape*, never their words.

## The frame: after Calvino

[Italo Calvino](https://en.wikipedia.org/wiki/Italo_Calvino), an Oulipo member, wrote *[If on a winter's night a traveler](https://en.wikipedia.org/wiki/If_on_a_winter%27s_night_a_traveler)*. It alternates chapters about "you, the Reader" with the first chapters of ten different novels, each of which breaks off just as it gets going.

tulip borrows that structure (and none of Calvino's words):

1. A **frame chapter** speaks to you directly and tells you what is happening.
2. An **incipit** (an opening) is written by the machine using one of the three procedures. It stops at a fork.
3. You choose. The next frame chapter tells you what you chose, how many bits it was worth, and what the machine did with it.

The titles of the incipits, read in order, form one sentence. The book ends when the story reaches an ending, after ten incipits, or when you close it.

The full program is in [`systems/compose-frame.md`](systems/compose-frame.md), with a worked example.

## The autopilot: a Type I machine

In the branching tale you can hand over the wheel. You write the book a **heading**: for each of the tale's 19 forks, first way or second way. A small **autopilot** then answers each fork from your table without asking, while the frame chapters go on telling you what it did. It is a [Type I](https://theconversation.com/understanding-the-four-types-of-ai-from-reactive-robots-to-self-aware-beings-67616) (reactive) machine: it sees only the fork in front of it, remembers nothing, and never adds a choice of its own. At node 11, where the first way leads back to node 11, it circles until the frame's ten-incipit limit stops it, because it cannot know it has been there before.

Each fork it takes costs you 0 bits; the heading is worth what it can actually change (about 6.4 bits, not 19). You can take the controls back at any fork. The rules are in [`docs/distil-type-i.md`](docs/distil-type-i.md); the program and a worked flight are in [`systems/fly-autopilot.md`](systems/fly-autopilot.md).

## A small example

You give the book your birthday, 25 November 1966. The book squares `11251966`, keeps the first fourteen digits, `12660673886515`, and uses digit *i* to pick line *i* from one of ten Shakespeare sonnets:

```text
Lo! in the orient when the gracious light
Who for thy self art so unprovident.
The argument all bare is of more worth
Than when it hath my added praise beside!
…
```

Then it tells you that your date was worth about 15 bits, that this kind of question can reach only 36,830 of the 10^14 possible poems, and that the squaring rule, not you, decided which.

## What is in this repository

| Path | What it covers |
|---|---|
| [`DISCLAIMER`](DISCLAIMER) | The one-line research-use notice. Agents read it first. |
| [`docs/read-repository.md`](docs/read-repository.md) | Where to start: which file to read for which task. |
| [`docs/follow-agent-contract.md`](docs/follow-agent-contract.md) | The rulebook. It wins over every other file if they disagree. |
| [`docs/pin-sources.md`](docs/pin-sources.md) | Which source texts may be used, and the exact version of each. |
| [`skills/`](skills) | The three procedures. |
| [`systems/compose-frame.md`](systems/compose-frame.md) | The writing frame that runs them with a Reader. |
| [`docs/distil-type-i.md`](docs/distil-type-i.md) | What a Type I (reactive) machine may and may not do. |
| [`systems/fly-autopilot.md`](systems/fly-autopilot.md) | The autopilot that walks the tale on your heading. |
| [`frame.json`](frame.json) | The pinned sources, frame settings and autopilot envelope. |
| [`ooc/tulip.og`](ooc/tulip.og) | A compact map of the files, for agents that follow links. |
| [`ref/tulip.py`](ref/tulip.py) | The Python standard-library-only deterministic Engine: RFC 8785 JCS event hashing, root chaining, T1–T13 replay, meter validation, and the `.og` checksum check. |
| [`ref/substitute_lexeme_adapter.py`](ref/substitute_lexeme_adapter.py) | Optional NLTK/`inflect` adapter. It verifies each NLTK archive against its pinned SHA-256 before extraction or unpickling. |
| [`traces/`](traces) | Offline golden traces for `combine-lines`, `fly-autopilot`, and `substitute-lexeme`, with public-domain and permitted structure-only inputs. |
| [`tests/test_tulip.py`](tests/test_tulip.py) | Unit and golden-trace replay tests, covering every §5 refusal code and the contract's falsification cases. |
| [`.github/workflows/ci.yml`](.github/workflows/ci.yml) | Runs the test suite on pushes and pull requests. |

**Agents** should start at `DISCLAIMER`, then [`docs/read-repository.md`](docs/read-repository.md). This README is a human overview only; where it differs from the contract, the contract is correct.

## Current status

- The stdlib-only [reference Engine and T1–T13 verifier](ref/tulip.py) replay three [golden traces](traces/) offline. The reference verifier accepts a fixed set of cited chapter templates so it can check claims without a model; it does not judge arbitrary prose.
- The contract specifies an [offline trace and fork bundle](docs/follow-agent-contract.md#8-portable-trace-and-fork-bundles), with an optional `meter.json` sidecar for provenance that does not affect replay or Reader choice bits.
- The S+n golden trace uses a small pretokenized fixture. To use the optional adapter, install NLTK and `inflect` from wheels matching the hashes in `frame.json`.
- The Shakespeare text in the source has a typing error that merges three lines into one; tulip records a repair (see [`docs/pin-sources.md`](docs/pin-sources.md)).
- If you edit `ooc/tulip.og`, recompute its checksum: sha256 of the file without its `checksum:` line.

## Org boundaries & kill gate

- [`wetwareorg/tulip`](https://github.com/wetwareorg/tulip) owns the human–machine writing frame, Oulipo procedures, and portable narrative trace format.
- [`wetwareorg/popper`](https://github.com/wetwareorg/popper) owns conjecture writing and keeps its inline writing-engine rules pinned to `tulip@a2b9560`.
- [`wetwareorg/verifier`](https://github.com/wetwareorg/verifier) owns the universal CPU verification kernel. It may call Tulip later; Tulip does not duplicate it.
- [`wetwareorg/reactor`](https://github.com/wetwareorg/reactor) owns the WET-189 core hardware vessel and is ring-fenced from this work.

No web UI or networked endpoint until the deterministic Engine and T1–T13 replay verifier pass CI and at least one real human-Reader trace records choice bits, Narrator token counts, and CPU cost.

## Glossary

| Term | Meaning |
|---|---|
| **Reader** | The person. The only one allowed to choose. |
| **Engine** | The machine following one procedure exactly. |
| **Narrator** | The agent writing the frame chapters. It may only report what happened. |
| **Hinge** | The fork where an incipit stops and you choose. |
| **Bit** | The unit of choice. Picking one of two real options is 1 bit; one of 36,830 is about 15. |
| **Trace** | The append-only record of every choice and every text. |
| **Clinamen** | A swerve: a key the machine picked at random, declared as such. |
| **Heading** | The table you give the autopilot: one way for each fork of the tale. |
| **Reflex** | One fork answered by the autopilot from your heading. Worth 0 bits. |

## Licence

MIT. See [`LICENSE`](LICENSE).
