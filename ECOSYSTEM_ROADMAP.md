# Roadmap — system-intelligence

Part of the [AI Video Production OS](https://github.com/kajisho5/AI-video-production-OS/blob/main/docs/ecosystem/ROADMAP.md) ecosystem: department **統制 (Governance)**, status `active`.
Written from a read-only audit of this repository on 2026-10-30. Each step below is meant to be one pull request; tick it off by linking the PR.

## Where it stands

v0.5.0, Python 3.11+. inspect, diagnose, report, watch, dashboard, check-updates, propose, execute, ... 60 test modules, CI on Ubuntu, macOS and Windows.

## What this repository owns

`ecosystem.json` gives each job to exactly one repository. Work outside this list belongs to its owner and is handed over, not re-implemented.

| Owned job | Status | Note |
|---|---|---|
| エコシステム監査 | partial | general-purpose auditor; reads capability contracts (#121) and ecosystem.json ownership (#122); `--read-only` audit mode (ADR-013); roadmap drift check (#129, ADR-015); field-readiness audit (#130, ADR-016); OS contract-shape check `si contract-check`, run by Velisa CI (#135, ADR-017); dependency-direction check `si layer-check` (#137, ADR-018); contract diff `si contract-diff` (#138, ADR-019) |

## Wiring

Used by the OS workflows, not by the agent: ecosystem-audit (`si watch`, `si roadmap-drift`, `si diagnose --field`), contract-shape (`si contract-check`), layering (`si layer-check`) and dashboard (`si diagnose .`).

## Steps

- [x] **1. Capability-contract discovery** — run `<skill> contract --json` read-only, validate against the OS schema ([#121](https://github.com/kajisho5/system-intelligence/pull/121), ADR-011)
  - Done when: artifacts-skill and ingest-skill schema problems appear as findings
- [x] **2. Ownership-map analyzer** — read ecosystem.json owns; flag overlaps and unowned jobs ([#122](https://github.com/kajisho5/system-intelligence/pull/122), ADR-012)
  - Done when: finds the publish / ffmpeg-skill platform-table overlap
- [x] **3. `--read-only` flag** — refuses execute/improve; used by the OS audit ([#123](https://github.com/kajisho5/system-intelligence/pull/123), ADR-013)
  - Done when: test
- [x] **4. macOS / Windows CI** ([#123](https://github.com/kajisho5/system-intelligence/pull/123), ADR-014)
  - Done when: CI green
- [x] **5. Field-readiness audit** — per skill, from contracts and CI: resume after a stop, progress events, error classes, long-file tests, hardware encoder use, alpha and loudness outputs; written as a table for the Control Room. Field review 2026-11-05 (Velisa ROADMAP, third round) ([#130](https://github.com/kajisho5/system-intelligence/pull/130), ADR-016)
  - なぜ要るか：現場で使えるスキルとまだ危ないスキルが、一覧で分かる
  - Done when: `si diagnose --field` lists every skill in `ecosystem.json` with each column filled or `unknown`
  - Done (ADR-016): `si diagnose --field --ownership-map ecosystem.json` from `--checkouts` or `--github`, with each skill's saved contract (`--contracts DIR`, `<repo>.json`); one row per component of `ecosystem.json`, seven columns, each cell `yes` / `no` / `unknown` with its evidence (contract file and JSON Pointer, or CI file, key and line, and the text matched). A contract key counts only at the top level or as one exact path; CI counts job ids, step names and `run` commands; what neither states, or states both ways, is `unknown`. A Markdown table, or a deterministic JSON report (`--json`, `--out DIR`). `tests/fixtures/field_readiness` covers yes, no, unknown and a contradiction
- [x] **6. Roadmap drift check** — `ECOSYSTEM_ROADMAP.md` steps against merged pull requests: a ticked step without a PR link, an unticked step whose PR merged, and a step that names another repository's step that does not exist ([#129](https://github.com/kajisho5/system-intelligence/pull/129), ADR-015)
  - なぜ要るか：多数のリポジトリの進捗表が実態とずれていくのを止められる
  - Done when: a fixture roadmap with each kind of drift gives three findings
  - Done (ADR-015): `si roadmap-drift <ecosystem.json>` from local checkouts (`--checkouts`, `--pulls`: no network) or `--github`; a Markdown table, or a deterministic JSON report (`--json`, `--out`) where each finding has its repository, step and evidence (file and line, PR number and URL, matched text). An unticked step that SKILL.md / CHANGELOG already describe as shipped is a candidate only; a step that says it is still open (`Partly done`, `Status: partial`, ...) is a note, not drift. `tests/fixtures/roadmap_drift` gives exactly three findings (a: alpha-skill step 2, b: step 3, c: beta-skill step 9)
- [x] **7. The OS contract-shape check, called from Velisa CI** — checking every component's capability contract against the OS shape is this repository's role, and Velisa CI calls it ([Velisa ownership decisions 2026-11-12](https://github.com/kajisho5/Velisa/blob/main/docs/ecosystem/DECISION_LOG.md)). When this step was written, contract checking existed (step 1, `--contract-schema`, default the bundled OS schema), but Velisa's workflows called only `si watch` (`scripts/ecosystem-audit.sh`) and `si diagnose .` (`dashboard.yml`). Read the schema from Velisa's `registry/` (the reference definition) instead of a bundled copy, or fail when the copy differs, and give Velisa one command to run over `ecosystem.json`. Side effects, signatures and isolation tests stay skillpact's; runtime version gates stay video-production-agent's ([#135](https://github.com/kajisho5/system-intelligence/pull/135), ADR-017; Velisa [#163](https://github.com/kajisho5/Velisa/pull/163), its ADR-018)
  - Done when: a Velisa CI job runs the check over every component with a contract and fails on a contract that breaks the schema
  - Done (ADR-017): `si contract-check <ecosystem.json> --contracts DIR --contract-schema FILE [--baseline FILE]`. Every `*.json` under DIR is matched to a component by file name or by its own identity (exact, or with `-skill` added) and validated; exit 1 on a break or a file that is not JSON. Known violations are accepted only through the baseline, each with a reason; an entry that matches nothing is reported as stale. The report says whether the bundled schema copy matches the given one; the copy was refreshed to Velisa's `registry/` file. Velisa's `contract-shape.yml` runs it over the agent's 21 pinned contracts with `registry/`'s schema (pinned v0.5.0, `7d0d1d2b`): 15 ok, 6 known (detection, diarization, dubbing, slide-sync, sound-design, voice-enhance: `dependencies[].id` instead of `skill_id`, and `skill` given as a string). The 12 components with no pinned JSON contract (ffmpeg-skill among them) are listed as `no_contract`
- [x] **8. Implemented commands no workflow ran** — `si roadmap-drift` (step 6) and `si diagnose --field --ownership-map` (step 5) worked, but when this step was written no Velisa workflow called them. Both were candidates for the Velisa workflow (the weekly ecosystem audit or the dashboard), read-only ([#135](https://github.com/kajisho5/system-intelligence/pull/135); Velisa [#163](https://github.com/kajisho5/Velisa/pull/163))
  - Done when: the Velisa workflow runs both, or a decision there says why not
  - Done: Velisa's weekly `ecosystem-audit.yml` runs `si roadmap-drift ecosystem.json --github` and `si diagnose --field --ownership-map ecosystem.json --checkouts .si-repos --contracts <agent pins>`, read-only, report-only (job summary and artifact). `--field --contracts` now also reads pinned files by their identity (#135). First run (dispatched on the PR branch): 32 of 33 roadmaps read, 69 drift findings; 33 field rows, 21 with a contract
- [x] **9. Dependency direction against the ecosystem's layers** — every call a component's contract declares goes to a lower layer, or is a listed exception with its reason; same-layer and upward calls are reported. Velisa CI calls it, report-only until its exception list is reviewed (Velisa ADR-019, decision D33) ([#137](https://github.com/kajisho5/system-intelligence/pull/137), ADR-018)
  - なぜ要るか：スキル同士が横や上に呼び合う依存が、気づかないうちに増えるのを止められる
  - Done when: a fixture with a downward, a same-layer, an upward and an excepted call gives one result each, and Velisa CI runs the check over the agent's pinned contracts
  - Done (ADR-018): `si layer-check <ecosystem.json> --contracts DIR --layering FILE [--report-only]`. Each component's `layer` from `ecosystem.json`, the layer order and the exceptions from the layering file; every `dependencies[]` entry naming another component (`skill_id` or `id`, kind `skill`/`app`/none) is a call; `violation` / `excepted` / `unclassified`, stale exceptions listed; packages, binaries, weights and `schema` entries are not calls. Velisa's `layering.yml` runs it with `--report-only` over the agent's pinned contracts and `registry/layering.json`
- [x] **10. Contract diff: additive or breaking, and the bump it needs** — a change to a component's `contract/contract.json` is classified mechanically as `none`, `additive` or `breaking`, with the recommended release bump, so a pull request shows whether dependents can float across it. Velisa runs it on pull requests through a reusable workflow, report-only ([#138](https://github.com/kajisho5/system-intelligence/pull/138), ADR-019)
  - なぜ要るか：契約の変更が互換を壊すかどうかを、人の目ではなく機械で判定し、版上げの種類を決められる
  - Done when: a fixture pair for each rule (key, enum value, entry, `required`, type, default, ordered list, guarantee, lifecycle, documentation, release version) gives its effect, and `--base-ref` compares two points of a git repository
  - Done (ADR-019): `si contract-diff OLD NEW` or `--base-ref REF [--head-ref REF] [--path contract/contract.json] [--repo DIR]`; every change with its JSON Pointer, effect and rule; the whole `none` / `additive` / `breaking`; before 1.0 breaking is a minor bump and additive a patch, from 1.0 breaking is major and additive minor; `--json` / `--out` give a deterministic `system-intelligence/contract-diff@1` report; exit 0 (`--fail-on-breaking`: 1 on breaking). Over the 13 skill repositories' committed contract histories every release-only change reads `none`

---
Engine for every media operation: [ffmpeg-skill](https://github.com/kajisho5/ffmpeg-skill) (42 tools, treated as complete). Orchestrator: [video-production-agent](https://github.com/kajisho5/video-production-agent).
