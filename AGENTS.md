<!-- ops-sync:begin — synced from portolan-sdi/portolan-ops. Edit there, not here. -->
# Portolan agent norms

All agents MUST read this document before starting work, with no exceptions, ever. (Claude Code does not read `AGENTS.md` but imports this file via a one-line `CLAUDE.md`.) Most of this content is synced downstream from `portolan-ops`. Put repo-specific instructions in `AGENTS.md`, never in `CLAUDE.md`, which the sync overwrites.

## Ground rules

Before you start work, read [norms/repos.md](https://github.com/portolan-sdi/portolan-ops/blob/main/norms/repos.md). Also read each norm the task touches: [norms/ci.md](https://github.com/portolan-sdi/portolan-ops/blob/main/norms/ci.md) for a workflow or CI change, [norms/prose.md](https://github.com/portolan-sdi/portolan-ops/blob/main/norms/prose.md) for prose you publish, and [norms/docs.md](https://github.com/portolan-sdi/portolan-ops/blob/main/norms/docs.md) for docs. The [policies](https://github.com/portolan-sdi/portolan-ops/blob/main/policies/) cover contribution, conduct, AI use, and security. Read the policy a task touches. Report a vulnerability as [SECURITY.md](https://github.com/portolan-sdi/portolan-ops/blob/main/policies/SECURITY.md) says.

The [portolan-spec](https://github.com/portolan-sdi/portolan-spec) repo is the absolute ground truth for the Portolan spec. All other tools are downstream of it.

Before documenting any command, flag, or API, verify that it exists.

Use conventional commits always.

All tickets and PRs MUST follow the [templates](https://github.com/portolan-sdi/portolan-ops/blob/main/templates/).

GitHub applies issue forms only in the web UI. With `gh issue create`, write each form field as a `### <field label>` heading, in the form's order. Include each field the selected form requires. When the form has a Priority field, give one of `P0` to `P3` from the [priority rubric](https://github.com/portolan-sdi/portolan-ops/blob/main/norms/repos.md#priority). Pass the form's type label with `--label`, and pass the body with `--body-file`.

## Org-wide facts

The canonical homepage is <https://www.portolan-sdi.org/>.

Community discussion happens in the [Portolan Google Group](https://groups.google.com/g/portolan) and the [Portolan channel](https://cloudnativegeo.slack.com/archives/C0A1JBH9529) in Cloud-Native Geo Slack. Planning happens in [org-level GitHub projects](https://github.com/orgs/portolan-sdi/projects/1).

Files between `ops-sync` markers are synced from [portolan-ops](https://github.com/portolan-sdi/portolan-ops). They are overwritten on every sync run. To change one, edit it in portolan-ops.

One canonical home per fact. If a value like a color, URL, or policy line exists in portolan-ops, link to it rather than copying it.
<!-- ops-sync:end -->

## This Repository

The Portolan mirror of Thünen's ThEO STAC API: build, sync and publish
tooling for `https://data.source.coop/portolan-mirrors/thuenen-theo/`.
README.md says what is mirrored and how the sync works;
docs/decisions.md says why.

### The publish boundary

`build/catalog/` (`publish_dir`) is the published catalog, and
`tools/build.py` generates all of it. `catalog/` holds only the
hand-written inputs: the root `catalog.json`, README.md and AGENTS.md
files, and the committed thumbnails. Never add a path outside `publish_dir`
to `tools/publish.py`.

### Data never enters git

The COGs stay on `eodata.thuenen.de` and are linked in place. Never commit
a GeoParquet, COG or harvest file: the item indexes, overviews and the
`_sync/` harvest are generated and published, and CI pulls them back with
`tools/sync.py --pull-only`. Thumbnails (PNG, 1.3 MB at most) are the
exception, because the sync cannot judge one.

### Upstream is fragile at scale

ThEO throttles a single unranged stream to about 370 KB/s. Use parallel
ranged reads for whole files (`tools/checksums.py`, 12 workers), and do not
run more than one bulk job against `eodata.thuenen.de` at a time.

### The conformance allow-list

`ACCEPTED` in `tests/test_conformance.py` holds only rules with a row in
`docs/conformance.md` giving the rule, where it fires, why it is accepted,
and the issue tracking its removal.

### Published agent guides

Every claim in a `catalog/**/AGENTS.md` is either quoted from ThEO's STAC
or measured from the files, and every query in them has been run. An
invented code, column or grid fact produces a confident wrong answer that
nothing downstream catches. `tests/test_claims.py` checks the claims it can.
