# Tokenizer Candidate/Resolver and ParsedRelease Migration Design

Date: 2026-07-11
Status: implemented; both A (parsing architecture) and B (business migration) are complete

## Background

The current tokenizer can already parse regular episodes, half episodes, ranges, collections, Movie, OVA/OAD,
PV, NCOP/NCED and titles without an episode number, and passes the existing regressions and the cross-source
release name matrix. However, `parser.py` still works by "masking immediately after a rule matches, then
modifying State in execution order". Once a low-priority rule consumes a span, later rules cannot recover the
original text, and the conflict strategy differs between fields.

In addition, the main business flow still compresses `ParsedRelease` into the old `Episode` through a
compatibility layer. Information such as ranges, batches, PV and half episodes is therefore rejected or lost.
Parsing capability and business capability need to be layered; `None` must not keep meaning both
"cannot parse" and "business does not handle this yet".

## Goals

1. Rules only produce immutable candidates; they do not modify the final state or consume text directly.
2. The Resolver handles priority, overlap, conflicts, and the reasons for acceptance and rejection uniformly.
3. Titles are rebuilt only from outside the ranges that the Resolver explicitly marks as
   `Decision.excluded_spans`; SHADOWED metadata may exclude its own marker, but does not exclude a title range
   that only holds if that metadata wins.
4. The default API stays lightweight and also offers an optional `ParseTrace` for diagnostics.
5. `TitleParser`, RSS preference deduplication and OffsetScanner consume `ParsedRelease` directly.
6. Keep the `raw_parser() -> Episode | None` compatibility interface to avoid migrating all callers at once.
7. Persist the hand-built corpus matrix and add conflict, invariant and robustness tests.

## Non-goals

- No new database tables in this round to persist PV, OP/ED or Batch.
- The downloader does not automatically download every parsable release in this round; an explicit policy
  decides whether it is consumable.
- No external anime parser or parser-combinator dependency.
- Performance optimization is not a goal; the local baseline on the 71-title golden corpus is about 150 µs per
  title, and about 164 µs per title with full trace enabled (about 9% extra overhead).

## A: Candidate → Resolver → Trace

The parsing flow changes to:

```text
normalize
  → scan segments/spans
  → rules emit Candidate[]
  → resolver accepts/rejects candidates
  → reconstruct titles from unconsumed spans
  → ParsedRelease + optional ParseTrace
```

Current data flow:

```mermaid
flowchart LR
    Raw[Release name] --> Normalize[normalize + segment scan]
    Normalize --> Rules[group / structural / media / technical collectors]
    Rules --> Observations[Observation + atomic Candidate]
    Observations --> Resolver[stable Resolver]
    Resolver --> Resolution[Claims + Decisions + excluded spans]
    Resolution --> Titles[residual title reconstruction]
    Titles --> Parsed[ParsedRelease]
    Resolution -. optional diagnostics .-> Trace[ParseTrace]

    Parsed --> Policy[release_policy]
    Policy --> TitleParser[TitleParser: Bangumi / Movie / reject]
    Policy --> RSS[RSS typed preference dedup]
    Policy --> Offset[Offset: positive integer weekly episode only]
    Parsed --> Legacy[legacy adapter: Episode | None]
```

Core types:

```python
@dataclass(frozen=True, slots=True)
class Span:
    segment: int
    start: int
    end: int

@dataclass(frozen=True, slots=True)
class Candidate:
    id: str
    rule_id: str
    spans: tuple[Span, ...]
    claims: Claims
    priority: int
    specificity: int = 0
    conflict_tags: frozenset[str] = frozenset()
    blocks: frozenset[str] = frozenset()

@dataclass(frozen=True, slots=True)
class Decision:
    candidate_id: str
    status: DecisionStatus
    reason: str

@dataclass(frozen=True, slots=True)
class ParseTrace:
    normalized: str
    observations: tuple[Observation, ...]
    candidates: tuple[Candidate, ...]
    claims: Claims
    decisions: tuple[Decision, ...]
    excluded_spans: tuple[Span, ...]
    residuals: tuple[str, ...]
    warnings: tuple[ResolutionWarning, ...]
```

The Resolver uses a stable order: priority → specificity → segment/span → rule id → candidate id.
A single-valued field accepts only one primary candidate; multi-valued fields such as codec/audio accept all
non-conflicting candidates; atomic Claims guarantee that `S02E05`, `OVA01` and ranges are not split into two
contradictory halves. Overlapping candidates record `SHADOWED / REJECTED_AS_TITLE / REJECTED_CONFLICT` reasons;
equal priority with different values produces a warning instead of a silent overwrite.

Actual module boundaries:

- `candidate.py`: Span, Observation, atomic Claims, Candidate and Decision.
- `resolver.py`: stable ordering, field conflicts, explicit block, overlapping spans, warnings and final Claims.
- `trace.py`: ParseTrace, TraceSegment and the optional ParseOutcome.
- `parser.py`: bracket scanning, group/structural/media/technical candidate collection, title reconstruction
  and orchestration.
- `result.py`: the stable public domain models ParsedRelease, MediaType and ReleaseKind.
- `release_policy.py`: business admission policy for persistence, preference deduplication and Offset.

Rule collection is still concentrated in `parser.py`; this is a deliberately kept point for later modular
refinement. Conflict resolution and business policy are already separated from that file and no longer depend on
rule execution order to modify `_State`.

## B: Business flow migration

The deterministic parsing path returns and consumes `ParsedRelease` directly. LLM results are first normalized
into the same model and then projected uniformly onto `Bangumi` or `Movie`, which removes the discrepancy of
"a deterministic Movie goes into the Movie table while an LLM Movie goes into the Bangumi table".

Business policy is separated from parse success:

| Release | Parse | TitleParser projection | RSS episode dedup | Offset |
|---|---|---|---|---|
| Regular integer episode | accept | Bangumi | participates | participates |
| Half episode | accept | Bangumi | participates with numeric key | no season offset |
| Movie | accept | Movie | no episode dedup | no |
| OVA/OAD/SP | accept | Bangumi special | uses type+number key | no |
| Range/Batch/Collection | accept | decided by policy, not auto-added by default | no single-episode dedup | no |
| PV/OP/ED | accept | not persisted by default | no | no |
| Title only | accept | not auto-added by default | no | no |

Migrated call sites:

- `TitleParser.raw_parser()`: the deterministic path calls `parse_release_title()` directly.
- RSS preference dedup: the key becomes
  `(bangumi_id, media_type, normalized_season, episode)`, sorted by `(preference_score, revision)`;
  dedup is skipped when there is no safe single-episode identity.
- OffsetScanner: consumes only `MediaType.EPISODE`, `ReleaseKind.SINGLE` and positive integer episode numbers.
- `raw_parser()`: remains a compatibility adapter for callers that have not been migrated.

## Testing strategy

1. `release_title_golden.json` persists 71 release names spanning Mikan, DMHY, Nyaa, Emby and Plex.
2. Golden tests snapshot the core fields exactly, instead of only asserting that the title contains a fragment.
3. Conflict tests cover group/metadata, Movie reserved words, year titles, multiple episode number candidates
   and overlapping spans.
4. Metamorphic tests verify that:
   - adding, removing or reordering technical tags does not change title, season or episode;
   - equivalent bracket layouts do not change the meaning;
   - adding a group does not change the media type;
   - every excluded span is valid and attributable; exclusive winners do not overlap each other, and the
     `OverlapPolicy.SHARED` overlay is an explicit exception.
5. Deterministic property matrix without new dependencies: 448 fixed random seed/mutation scenarios covering
   Unicode, brackets, technical tags and unknown tags, guaranteeing determinism and no exceptions.
6. Downstream tests verify that range/PV do not enter single-episode dedup, OVA does not pollute Offset, and the
   LLM and deterministic projections of Movie agree.

## Performance baseline

The tokenizer benchmark is a pure standard library CLI. It does not introduce `pytest-benchmark`, and no
machine-dependent speed threshold is set in regular tests or CI:

```bash
cd backend

# 71 real-world titles; measures plain, Trace and Trace overhead
uv run python scripts/benchmark_tokenizer.py

# add the fixed stress corpus and save raw samples for recomputation
uv run python scripts/benchmark_tokenizer.py \
  --suite all --format json --output tokenizer-benchmark.json

# only checks the benchmark flow; not valid performance data
uv run python scripts/benchmark_tokenizer.py \
  --suite all --warmup-rounds 1 --samples 1 --loops 1
```

By default it warms up for 20 rounds, then calibrates the loops for each group so that every sample lasts at
least 250 ms, and finally collects 7 samples. The primary metric is the median per release name, with p95, MAD,
throughput and the full `sample_elapsed_ns` as supporting figures. The real corpus is divided into episode,
cardinality, media, ambiguous and technical; the stress suite separately observes 1/4/16/64 technical tags and
conflicting markers, so synthetic input does not pollute the real corpus totals.

When comparing two results, check at least Python, platform, commit, worktree dirty state and the corpus
SHA-256. Consistency between Plain and Trace results is verified outside the timed region; corpus loading, GC
collect, report serialization and output are not counted in sample time.

## Migration and rollback

The existing parser results serve first as the characterization baseline; after implementing
Candidate/Resolver, a full golden comparison is run. Phase B keeps the legacy adapter, so any consumer that has
not been migrated can fall back to the old interface. New business policy is expressed centrally through small
functions and is not written back into the parser.

Acceptance criteria: full pytest, Ruff and Mypy pass; the golden corpus has no unexplained differences;
ParseTrace can name the rule and the acceptance reason for every consumed span.
