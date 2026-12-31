# 3.3.4 Beta and Universal Parser History Integration Design

## Background

The `3.3.4-beta.1` tag points directly to the head of PR #1074, `86e39811`. The universal parser work on the
current `3.3-dev` evolved independently from the common baseline `31edfd84` and included, through merges, two
sets of commits that are patch-equivalent but have different SHAs. Merging the two branches directly would keep
duplicate history, and rebasing the current merge commit directly would replay the same patches again.

The calendar fix `be8d23c3` is a direct child of the beta tag, so it is used as the new integration baseline.
Only the 13 commits `31edfd84..bd04460b` of the linear `refactor/generic-resource-tokenizer` branch are
replayed.

## Option comparison

1. **Merge #1074 directly into the existing 3.3-dev**: no history rewrite, but duplicate parser commits are
   kept, and the semantics of the migration/raw parser conflicts are unclear.
2. **Rebase the existing 3.3-dev**: that branch contains merge commits and two sets of patch-equivalent commits,
   so the same changes would be applied twice.
3. **Replay the linear tokenizer branch on beta + calendar fix**: smallest history, lets the three substantive
   conflicts be resolved one by one, and keeps the authentication and E2E work of the released beta. This option
   is chosen.

## Database migrations

The released beta uses:

- v18: multi-user fields and indexes;
- v19: persistent sessions and API tokens;
- v20: rebuild of the scope-aware token table.

The old tokenizer development branch also once used v18 for the Movie table. The final history must keep the
beta's v18-v20 and must not renumber or rerun v20: the v20 guard is deliberately always false, and running it
again would rebuild the token table again.

New migrations:

- v21: guarded creation of the Movie table and indexes;
- v22: guarded repair of the three columns and two indexes of the multi-user v18.

v22 serves databases that already ran the old `3.3-dev`: their `schema_version=18` and Movie exists, but the
user table lacks the beta v18 fields. The upgrade runs v19-v22 in order and ends up with both the
authentication and the Movie schema.

## Conflict strategy

- `raw_parser.py` keeps the selector-aware Classic/Preview compatibility entry point; the beta's version number
  and Movie title fixes are covered by the new tokenizer and regression tests.
- OffsetScanner keeps the selector + `is_offset_signal`, and also keeps the beta's #1072, CRC and
  no-false-review tests.
- The Database facade keeps both `AuthDatabase`/`begin_write` and `MovieDatabase`.
- #1076 is not replayed: the beta's `af0c8833` already covers TV/Movie search, the retry without spaces and the
  fallback more completely with `urlencode` and multilingual tests.

## Verification and release

Three real upgrade lineages must be covered:

1. stable v17 -> v22;
2. `3.3.4-beta.1` auth v20 -> v22;
3. old tokenizer Movie v18 -> v22.

Each path verifies the schema version, the user fields, the auth/session/token tables and indexes, and that the
Movie table and existing data are all preserved. Then run the full backend tests, Ruff, Black and Mypy, plus
frontend Vitest, type check, ESLint and production build. Finally update `3.3-dev` with `--force-with-lease`,
and keep a local backup ref of the old `438aec67` in case of concurrent remote updates or a needed rollback.
