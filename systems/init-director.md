# `init-director` — Sobol QMC Scene Director

`type: resource.system` · `spec: agent.system` · subordinate to `docs/follow-agent-contract.md`, which governs on any conflict.

On each Scene Init, tulip initialises a **Director** (`DIRECTOR 🎛️`) over typed **quantitative** and **categorical** axes and evaluates them with a deterministic **Sobol quasi-Monte Carlo** sequence (`new-joe-kuo-6.21201`, Gray-code stepping, Owen/Burley 32-bit scrambling keyed by BLAKE3). Every draw is a declared machine clinamen: it carries **0 Reader bits**, is logged in the trace with its seed, Sobol index, unit-hypercube point, and resolved dials, and replays identically under T8, T12, and T14.

## Specification

```json { type: notebook.cell }
{
  "id": "systems/init-director.md",
  "type": "resource.system",
  "role": "initialise per-scene quantitative and categorical Director dials via deterministic Sobol QMC",
  "reads": ["frame.json", "docs/follow-agent-contract.md"],
  "writes": ["director events in the trace (world: machine, bits: 0)"],
  "must": [
    "evaluate every Director axis from a declared Sobol QMC stream",
    "derive the stream seed deterministically via BLAKE3",
    "record schema, seed, index, point, and resolved quantitative/categorical dials in the trace",
    "count 0 Reader bits for every Director draw",
    "replay byte-identically from (schema, seed, index)"
  ],
  "check": ["T8", "T12", "T14"]
}
```

## Graph

- ← [../docs/follow-agent-contract.md](../docs/follow-agent-contract.md)
- → [compose-frame.md](compose-frame.md)

## Composition

```toml { type: notebook.cell }
technique = "Sobol quasi-Monte Carlo (new-joe-kuo-6.21201, d <= 32)"
stepping = "Gray-code random access: gray(i) = i XOR (i >>> 1)"
scrambling = "Owen/Burley 32-bit nested uniform scrambling keyed by BLAKE3(seed || dim)"
axes = ["quantitative (linear | log | integer, optional latent)", "categorical (uniform | weighted)"]
world = "machine"
bits = 0
schemas = ["tulip.staging.v1", "tulip.scene.v1", "tulip.fallback.v1"]
```

## Indications

- A frame initialises a new scene (or 4-slot concept staging) and needs low-discrepancy variation across cinematography, staging archetypes, or latent physical scales without introducing undeclared randomness (`pure_chance`).
- Multiple shots or scenes in one session must span the parameter space evenly rather than clustering like unstratified pseudo-random draws.

## Contraindications

- Never use unseeded or runtime pseudo-randomness (`Math.random`, temperature sampling) for Director dials (`pure_chance`).
- Never count a Director draw as Reader choice bits; every `director` event carries `bits: 0`.
- Never let a Director draw alter a Reader's `choice` or override a pinned Engine rule.

## Algorithm

### Axis grammar

```text { type: notebook.cell }
QuantitativeAxis = { kind: "quantitative", name, min, max,
                     scale?: "linear" | "log" | "integer", precision?: Integer,
                     unit?: String, latent?: Boolean }
CategoricalAxis  = { kind: "categorical", name, categories: [String],
                     weights?: [Number] }
DirectorSchema   = { name: String, axes: [QuantitativeAxis | CategoricalAxis] }
```

- **Quantitative transform** from `u ∈ [0, 1)`:
  - `linear`: `round(min + u * (max - min), precision)`
  - `log`: `round(min * (max / min)^u, precision)` (requires `min > 0`, `max > 0`)
  - `integer`: `min + floor(u * (max - min + 1))` clamped to `[min, max]`
- **Categorical transform** from `u ∈ [0, 1)`:
  - Uniform: `categories[min(len - 1, floor(u * len))]`. Choosing `len` as a power of 2 guarantees pairwise-disjoint buckets across any dyadic `2^k` Sobol prefix (e.g., 4 staging slots over 8 archetypes or 4 times of day never collide).
  - Weighted: inverse-CDF over normalised `weights`.

### Scene Init program

```text { type: notebook.cell }
PROGRAM init-director(session_id, scene_title, scene_index, shot_count) {
  seed := blake3_hex16("tulip-director:v1:" || session_id || ":" || scene_title);
  seq  := SobolSequence(dimensions = len(SCENE_DIRECTOR_SCHEMA.axes),
                        seed = seed, scramble = true);
  base := scene_index * (shot_count + 1);
  scene_sample := sample(SCENE_DIRECTOR_SCHEMA, seq, base);
  shot_samples := [sample(SCENE_DIRECTOR_SCHEMA, seq, base + 1 + j) for j in 0..shot_count-1];
  EMIT { world: "machine", kind: "director", bits: 0,
         director: { schema: "tulip.scene.v1", seed, scrambled: true,
                     sceneIndex: scene_index, sobolStartIndex: base,
                     scene: scene_sample, shots: shot_samples } };
}
```

- **Staging stratification (`tulip.staging.v1`)**: before Reader staging selection, draw `count = 4` points from a single `(t, 2, s)`-net Sobol prefix (`index = 0..3`). Because `archetype` (8), `time` (4), and `interior` (2) are powers of 2, the 4 candidates are guaranteed to span 4 distinct archetypes, 4 distinct times of day, and a balanced 2 `INT` / 2 `EXT` split for every seed. Record `director_slot` on each surviving staging trace entry when validation drops candidates.
- **Session stream**: one session-level Sobol stream advances across Scene Init events (`sceneIndex = 0, 1, ...`) so consecutive scenes remain mutually stratified without reusing points.

## Worked trace

```json { type: notebook.cell }
{"seq":5,"world":"machine","kind":"director","bits":0,"director":{"schema":"tulip.scene.v1","seed":"5e2f6225a19c8e10","scrambled":true,"sceneIndex":0,"sobolStartIndex":0,"scene":{"index":0,"point":[0.421,0.183,0.614],"quantitative":{"focal_length_mm":35,"stylize":574,"chaos":18},"categorical":{"framing":"wide shot","lighting":"overcast diffused","camera_motion":"static tripod"}},"shots":[]},"cites":[4]}
```

## Replay

```text { type: notebook.cell }
replay_director(event):
    assert event.world == "machine" and event.bits == 0
    seq := SobolSequence(len(schema.axes), event.director.seed, event.director.scrambled)
    assert sample(schema, seq, event.director.sobolStartIndex) == event.director.scene
    for j, shot in enumerate(event.director.shots):
        assert sample(schema, seq, event.director.sobolStartIndex + 1 + j) == shot
```

## Citations

| Pin | Supports |
|---|---|
| [Joe & Kuo (2008/2010), `new-joe-kuo-6.21201`](https://web.maths.unsw.edu.au/~fkuo/sobol/) | Sobol primitive polynomials and direction numbers up to `d = 32` |
| [Burley (2020), *Practical Hash-based Owen Scrambling*](https://jcgt.org/published/0009/04/01/) | O(1) random-access 32-bit nested uniform scrambling preserving `(t, m, s)`-net balance |
| [Clinamen](https://en.wikipedia.org/wiki/Clinamen) | declared machine swerve carrying 0 Reader bits |

## Falsification

| Challenge | Failure signal |
|---|---|
| Draw a Director dial with `Math.random()` instead of Sobol | T12, T14, `pure_chance` |
| Count a Director draw toward `edge_bits` (`bits > 0`) | T14 |
| Replay a `director` event with a different seed or direction table and accept differing dials | T8, T14, `drift` |
| Drop a staging candidate without preserving `director_slot` on surviving entries | replay provenance mismatch |

## Licence

MIT, see `LICENSE`.
