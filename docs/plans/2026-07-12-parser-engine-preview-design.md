# Classic / Preview Parser Selection Design

## Background

The new candidate/resolver tokenizer has completed generic release parsing and support for ranges, OVA, movies
and mixed collections, but still needs gradual validation in real user environments. Shipping the stable old
tokenizer and the new tokenizer in the same version, with the user choosing explicitly, makes it possible to
release Preview without changing default behavior.

Classic here means the implementation before this tokenizer refactor, i.e. commit `64e29c2d`, not the earlier
regex `raw_parser`.

## Confirmed product decisions

- Both fresh installs and existing configurations default to Classic.
- Preview must be chosen by the user.
- The two parsers are switched strictly; a Preview failure does not automatically fall back to Classic.
- The user-configured LLM primary/fallback logic keeps its existing semantics, but cannot override Preview's
  safe rejection of releases such as range, collection and PV.
- Preview can ship with the version and introduces no separate runtime package or database migration.

## Configuration and interface

Add a stable configuration value in `rss_parser`:

```toml
[rss_parser]
engine = "classic" # classic | tokenizer
```

The configuration values are `classic` / `tokenizer`, so the configuration does not have to be migrated again
when Preview becomes official. Old configurations without the field are filled with `classic` by the Pydantic
model; invalid values make the configuration API return a validation error.

The parsing settings page adds a "Title Parser" select below "Enable parser":

- `Classic Parser (Stable)` → `classic`
- `Universal Parser (Preview)` → `tokenizer`

The help text states that Classic preserves existing behavior and that Preview supports episodes, OVAs, movies,
ranges and mixed collections, and makes clear that the two modes never fall back to each other automatically.
The interface keeps using the existing `ab-setting` and select components, without new dialogs or pages.

## Backend architecture

Keep two independent implementations:

- `tokenizer/classic.py`: the old tokenizer frozen at commit `64e29c2d`.
- The current `tokenizer/parser.py`: the candidate/resolver Preview implementation.

Add a central selector, for example `module/parser/analyser/selector.py`. The selector reads
`settings.rss_parser.engine` only once at the start of a parse and returns the `ParsedRelease` of the chosen
implementation; Preview can also return a native trace, and Classic does not fake one.

```mermaid
flowchart LR
    Config["rss_parser.engine"] --> Selector["Parser selector"]
    Selector -->|classic| Classic["Classic tokenizer"]
    Selector -->|tokenizer| Preview["New tokenizer (Preview)"]
    Classic --> Result["ParsedRelease"]
    Preview --> Result
    Result --> Consumers["Create / match / dedup / Movie / Offset"]
```

All runtime consumers must use the selector:

- `TitleParser`
- RSS engine and preference dedup
- Bangumi and Movie matching
- OffsetScanner
- the `analyser/raw_parser.py` compatibility entry point

The low-level `tokenizer.parse_release_title()` remains the Preview primitive, called directly by golden tests,
trace, benchmark and diagnostic tools, unaffected by the global configuration.

## Data flow and error handling

Saving the configuration follows the existing config reload flow. The engine is captured once per release parse,
so a config reload cannot make different stages of the same release use different implementations; new tasks
read the updated configuration.

- Classic returns `None`: handled as before with Classic and the current LLM configuration.
- Preview returns `None`: record the Preview failure and do not call Classic.
- Preview returns a type that cannot be stored: the release policy still rejects it, and the LLM must not bypass
  that.
- Invalid engine: rejected at the configuration layer, not silently corrected at runtime.
- Logs should include the actual engine, to help user feedback and troubleshooting.

## Test plan

### Classic frozen regression

Restore the implementation and representative tests from `64e29c2d`, covering title, season, episode number,
Movie, OVA and known edge cases. Add at least one sample where Classic and Preview results differ, to prove the
two options are not the same implementation under different labels.

### Configuration and selector

- A missing engine defaults to `classic`.
- GET/PATCH can save both valid values; invalid values return 422.
- Both modes of the selector really dispatch differently, and one parse reads the configuration only once.
- Classic is not called when Preview fails.

### Business integration

Verify that `TitleParser`, RSS matching, preference dedup, Bangumi/Movie matching, OffsetScanner and the
compatibility entry point all follow the same engine. Under Preview the three fixed Mikan scenarios must produce
the new results; default Classic must keep the pre-refactor behavior.

### Frontend

Update the config types, default mock, Chinese and English copy and the setting item, and run type check, ESLint
and production build. The selector uses the existing labeled form component, preserving keyboard access and
focus behavior.

## Release and rollback

- Both parsers are packaged with the current development version.
- The default is always Classic; users are not migrated to Preview automatically.
- The changelog describes Preview capabilities, limitations and how to switch back to Classic.
- No database schema change.
- Rollback only requires selecting Classic on the settings page; no program downgrade or database change.

## Acceptance criteria

1. Default installs and old configurations behave the same as `64e29c2d`.
2. After choosing Preview, the new tokenizer's range and mixed release fixes take effect.
3. All business consumers use the same parser for the same release.
4. A Preview failure does not fall back to Classic, and safe rejections are not bypassed by the LLM.
5. Full backend tests, static checks, and frontend type check, lint and production build all pass.
