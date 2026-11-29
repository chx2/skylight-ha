# Instructions for agents

A Home Assistant custom integration for Skylight frames. The user guide is
[README.md](README.md); how to test is in [docs/TESTING.md](docs/TESTING.md).

## Working on the code

- `api.py`, `models.py` and `sidekick.py` don't import Home Assistant. Keep it that way.
- Skylight has no public API. Mark any request or response you haven't seen working live
  as unverified, in the code and in `docs/TESTING.md`. When a response might differ from
  what you expect, fail open: don't hide a feature because of a guess.
- Edit `scripts/gen_strings.py`, then run it. Never edit `services.yaml`, `strings.json`
  or `translations/en.json` by hand.
- The cards are plain JavaScript in `frontend/skylight-cards.js`, with no build step.
  - Escape everything from Skylight with `esc()`, and pass colours through `safeColor()`.
  - In cards that draw with `_paint()`, give form fields an `id` so they keep their values
    when the card redraws. Add `data-live` to controls drawn from the card's own state.
  - Add each new card setting to the card's form in `EDITORS`, with a label in `FIELDS`.
    If it isn't off or empty by default, add it to `defaults` too. Opening the editor must
    not change the YAML, and settings that aren't on the form must be kept. If Home
    Assistant needs to load different data for it, add it to `DATA_SETTINGS`.
  - Find Skylight entities with `findEntity()`, not by entity ID, because people rename them.
  - Home Assistant makes a new preview for every edit, so previews must not send a request
    to Skylight each time.
  - Try changes in `tests/frontend/cards.html`, at phone width and in dark mode too.
    That page doesn't include the card picker or editor, so test changes to those in
    Home Assistant itself.
- Add tests for behaviour changes. Before opening a pull request, run the checks in
  `docs/TESTING.md` and `python scripts/check_version.py`.

## Versions

Versions follow [Semantic Versioning](https://semver.org/) (`MAJOR.MINOR.PATCH`). What
counts as public: entity IDs and unique IDs, actions with their fields and responses,
events, options, card types with their settings, and the minimum Home Assistant version.

| Change | Bump | From 0.1.0 |
|---|---|---|
| Bug fix that doesn't change anything public | PATCH | 0.1.1 |
| New feature that breaks nothing: an action, field, entity, option or card | MINOR | 0.2.0 |
| Breaking change: something public is removed, renamed or behaves differently, people have to set the integration up again, or a newer Home Assistant is needed | MINOR while below 1.0.0, then MAJOR | 0.2.0 |

Use the largest bump that applies. Going to 1.0.0 is the maintainer's decision; never do
it on your own. The config entry version in `config_flow.py` is separate: it only changes
when stored data needs migrating.

**Every pull request that changes what people install** (anything under
`custom_components/skylight/`, or the minimum version in `hacs.json`) must:

1. Set the new version in `custom_components/skylight/manifest.json` and `pyproject.toml`.
   The card's URL includes it, so browsers won't load changed cards without a bump.
2. Add a `## [X.Y.Z] - YYYY-MM-DD` section at the top of `CHANGELOG.md`, and its link at
   the bottom. Write for users, under Added, Changed, Deprecated, Removed, Fixed or
   Security. Start breaking changes with **Breaking:** and say what to do about them.

If another pull request takes that version first, move to the next one. Changes to only
docs, tests, CI or scripts need no new version and no release.

## Releases

**When to tag:** once a pull request with a new version has been **merged into `main`** and
CI has passed on that commit. Each version gets one tag.

**When not to tag:**

- on a branch, or before the pull request is merged;
- when CI on `main` is failing or still running;
- when the version hasn't changed (docs, tests, CI and scripts);
- when the maintainer hasn't asked for a release. Pushing a tag publishes to everyone, so
  ask first. Merging a pull request isn't permission to release it.

**How to tag:** use an annotated tag named `v` plus the version, on the merged commit:

```sh
git switch main && git pull --ff-only
python scripts/check_version.py v0.1.0
git tag -a v0.1.0 -m "v0.1.0"
git push origin v0.1.0
```

Push only that tag, never `--tags`. `.github/workflows/release.yml` then checks that the
tag is on `main` and matches the version files, and publishes a GitHub release with that
version's changelog. Check that it succeeded.

**Never move, reuse or delete a published tag.** If a release is bad, fix it in a new
PATCH version. `v0.0.1` is the exception to this process: it marks the code from before
semantic versioning, was tagged before this workflow existed, and has no GitHub release.
