---
plan: recipe-box-tags
schema: 1
tier: lite
status: reconciled
repos: [recipe-box]
created: 2026-01-10
---

# Recipe box: tag recipes and filter by tag

## Purpose
Recipe box is a small command-line app that stores recipes in one JSON file. People with more than a
few dozen recipes cannot find "all the soups" without scrolling. Let them tag a recipe and list
recipes by tag.

## Charter
- **Goal:** `recipebox tag <id> <tag>` adds a tag; `recipebox list --tag <tag>` lists only matching recipes.
- **Non-goals:** tag renaming, tag colours, search by ingredient, any web interface.
- **Boundaries:** no phase changes `recipebox/importers/` or the order of recipes in `list` output.
- **Invariants:** a `recipes.json` written by the current release still loads unchanged; recipes with no tags still list.
- **Done when:** UT-01, UT-02 and RT-01 pass; the Verify steps below work on a fresh copy of the app.

## Prior art
The `prior-art` agent returned NEAR: `recipebox/store.py:41` `filter_recipes(recipes, predicate)` already
filters the list for `list --author`, and `recipebox/cli.py:88` shows how `--author` is parsed. This plan
generalizes that filter path with a tag predicate instead of writing a second one. No existing tag code
was found on any branch or in the tests.

## Scope
| Phase | Goal | Files touched | Exit tests |
| --- | --- | --- | --- |
| P1 | Store tags and filter by tag | `recipebox/store.py`, `recipebox/cli.py`, `tests/test_tags.py`, `tests/test_store_compat.py` | UT-01, UT-02, RT-01 |

## Tests
| Id | Type | Target (file + symbol) | Cases: input → expected | Test file |
| --- | --- | --- | --- | --- |
| UT-01 | unit | `recipebox/store.py:add_tag` | new tag → added once; same tag twice → still one; mixed case "Soup" and "soup" → one tag "soup"; empty tag → ValueError; unknown recipe id → KeyError | `tests/test_tags.py` |
| UT-02 | unit | `recipebox/store.py:has_tag` with `filter_recipes` | tag present → recipe kept; absent → dropped; recipe with no `tags` key → dropped, no error; empty box → empty list | `tests/test_tags.py` |
| RT-01 | regression | old `recipes.json` (no `tags` field) still loads, lists in the same order, and saves without losing fields | golden file `tests/fixtures/recipes-v1.json` loaded, listed and saved; output compared byte for byte with `tests/fixtures/recipes-v1.expected.json` | `tests/test_store_compat.py` |

Test-first: UT-01 and UT-02 are written before `add_tag` and `has_tag`. RT-01 is written first and must pass on the current code before any change.

## Merge policy

```yaml
merge_policy:
  depth: feature-only
```

## Execution

intake: asked

```yaml
execution:
  autonomy: stop-at-each-phase
  models: {strong: opus, standard: sonnet, cheap: haiku}
  phase_models:
    P1: {phase: standard/medium, test: standard/medium, red_team: strong/medium, reason: "small change in two files; the only risk is the saved file format, which RT-01 guards"}
  prior_art:
    plan_level: PLAN.md
    per_phase: required
```

## Rollout
On by default. The new `tags` field is optional, so files written before this change keep working.

## Documentation
Add the two new commands to the app's README usage section. Nothing else needs documenting.

## Verify
1. Copy `tests/fixtures/recipes-v1.json` to a scratch folder and point the app at it.
2. `recipebox list` shows the same recipes in the same order as before the change.
3. `recipebox tag 3 soup`, then `recipebox list --tag soup` shows recipe 3 only.
4. `recipebox tag 3 Soup` does not add a second tag.
5. `python3 -m unittest discover -s tests` passes.
