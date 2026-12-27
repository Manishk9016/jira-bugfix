---
name: project-memory
description: Builds and refreshes the stored understanding of a code project in one fixed folder - what each file does, how modules depend on each other (dependency graph), how to run and test, and what the project does not have. Use when the user asks to build, update, sync move, or look something up in the project memory or mental model, or asks what a change to a file or function would affect.
---

# Project memory

The memory exists so that nobody rereads the whole project for every bug. It describes the base branch (usually main).

There is one memory per project, shared by all tickets and sessions. `BF status` prints where it is: `<memory folder>/<project>/` if the user chose a folder, otherwise `.bugfix/memory/`. Never make a second copy in a ticket's folder. To choose or change the place, run `BF set memory <folder>`, which moves what exists.

| File in the memory folder | What it holds | Who writes it |
|---|---|---|
| `INDEX.md` | what the project is, commands, how it fits together, what it does NOT have, traps | you |
| `modules/*.md` | per folder: a summary, and one line per file | script adds files and symbols, you add meaning |
| `graph.json`, `graph.md` | which file uses which; module map | script |
| `lessons.md` | what merged tickets taught | script, from each ticket's `lesson.md` |

`BF` = `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bugfix.py"`, or the command you were given.

Tickets read it and never write to it. Only one session updates it at a time: `BF memory-sync` makes yours the writer until `BF memory-done` (or for 30 minutes), and a hook blocks edits from anyone else. If it answers `BUSY`, read what is there and do not write.

## Update

1. `BF init` if `.bugfix` is missing, then `BF memory-sync`. It compares the last synced commit with the base branch, refreshes the file list, symbols and graph, and prints what changed. It costs no tokens and does not fetch: the pipeline fetches after the user's OK. When used alone, ask before running `git fetch`.
2. For each file marked `[recheck since <commit>]`, look at what changed (`git diff <commit>..<new> -- <file>`), correct the line if needed, and remove the mark.
3. For each `(not described yet)`, replace it with one line on what the file is responsible for. Keep the line format `` - `path` — text | symbols: ... `` because the script reads it, and leave the symbols alone. The `@<commit>` at the end of a description is the version it was last checked against. The script adds it, so when you rewrite a line leave it out.
4. Update each affected module summary: purpose, entry points, the main flow through it, outside systems it talks to.
5. Fix `INDEX.md` wherever the new commits made it untrue. Take commands from CI config and manifests rather than guessing. If `BF config` shows no `setup_command` or `test_command`, set them with `BF set`.
6. `BF memory-done` stamps finished lines with the commit, shows what is left, and lets others write again. Always end with it. An agent in the pipeline leaves this step to the orchestrator.

Read the files at the base branch: `git show <ref>:<path>`, or a worktree that was just created from it. The user's own checkout may be on another branch.

**What the project does NOT have** saves the most time later: no retry on payment calls, no tests for `billing/`, no migration tool, admin UI lives in another repo. Write only what you checked.

Write what someone hunting a bug needs: responsibilities, hidden rules, side effects, surprising links. Do not restate the code. Never store passwords, keys or customer data.

## Big project

Above roughly 300 files, do not describe everything on the first day; most of it would never be read. The script already lists every file with its symbols and links. So:
1. Fill in `INDEX.md`.
2. Write a summary for each module, starting with those that have the most users in `graph.md`.
3. Describe single files only in the modules that the current tickets touch. The rest gets described when a ticket first reaches it, so the memory grows where the bugs are.

## Look something up

1. Read `INDEX.md`, then search `modules/` for the feature's words, and open only the notes that match.
2. `BF graph <file or function>` shows what it depends on, what uses it (two steps out; `--depth` for more), and which tests reach it.
3. Then open the real code. Memory tells you where to look, the code is the truth. If they disagree, trust the code. Correct the note only if you are the one updating the memory; otherwise report the wrong line in your final message. Read a line marked `[recheck ...]` as possibly out of date.

The graph is built from text, so it cannot see dynamic calls: reflection, dependency injection, events, queues, HTTP between services, names built from strings. Search for those separately.
