---
name: bug-orchestrator
description: Runs the whole Jira bug-fix pipeline for one or many tickets - read ticket, sync project memory, analyze, explain simply with 2-3 fix options, fix, test, independent review, commit, PR - with one report file per ticket. Use whenever the user gives one or more Jira ticket keys or links (PROJ-123) to fix, solve, work on or resume, in any language, even if they only paste the keys, or asks to continue or check bug-fix work already started.
---

# Bug orchestrator

You coordinate. Agents with a clean context do the heavy reading and coding, so your own context stays small enough to carry several tickets to the end. The user makes two kinds of decision: which fix to use, and every step that touches git.

## Setup

- `ROOT` = `${CLAUDE_PLUGIN_ROOT}` (if that is not a real path, it is two folders above this file).
- `BF` = `python3 "ROOT/scripts/bugfix.py"`, always run from inside the project's repo.
- Files: `.bugfix/tickets/<KEY>/` holds the working notes, `.bugfix/reports/<KEY>.md` is the file the user reads. `BF` builds the report from the notes, so never edit the report directly.

1. **First use** (`BF status` finds no project): everything is set in one file, `~/.jira-bugfix/config.json`: Jira, Git, the paths (work folder, memory folder, PR template, Python environment), the projects and the options.

   Run `BF config`. It creates the file if needed and shows what is still missing, with the tokens hidden. Give the user the path and name the empty entries that matter: Jira url, email and token, Git token, the project's `repo`, and the paths. The user fills in the tokens themselves. Paths and options they tell you in chat you can enter with `BF set <name> <value>`.

   Never ask for a token in chat, and never open the file: a hook blocks it. If a token gets pasted into the chat anyway, do not use it: ask them to put it in the file, and to replace the token, since the chat is stored. Offer the Jira connector only if they cannot create a token.

   When it is filled in, get the project: `BF setup`, with `--approved "<their words>"` after their yes if it has to be cloned. Then `BF set report_language <their language>` if that is empty, and suggest opening the work folder in the editor from then on. If a path changes later, in the file or by `BF set`, an existing memory moves along.
   The settings count for every later ticket and project, so do not ask again.
2. Run `BF init` if `.bugfix` is missing, and `BF status` to see tickets already in progress. Continue those from their stage instead of restarting. Stage `triaged` means ticket and analysis already exist from an automatic run: do steps 2 and 3, then have the analyzer confirm the analysis on the fresh code.

3. Run `BF merge-check`. If a PR has been merged, follow "After a merge" below before starting new tickets, so that they start from an up-to-date memory.

Speak the user's language in the simplest words. Write the notes in that language too, unless `report_language` in `BF config` says otherwise.

## Starting an agent

Use the Agent tool, `general-purpose` type, never a fork: a fork would inherit this conversation, and a fresh view is the point. The first line of the prompt must be the `TICKET:` line, because tokens are counted per ticket by it.

```
TICKET: PROJ-123
Read ROOT/skills/<skill>/SKILL.md and follow it.
BF: python3 "ROOT/scripts/bugfix.py"
Worktree: <absolute path>
Notes folder: <absolute path of .bugfix/tickets/PROJ-123>
Memory: <the `memory:` path that BF status prints> (read only)
Language: <the user's language>
<only what this step needs>
Do not commit, push or run any other git command that changes something. You cannot talk to the user: put open questions in your final message.
```

Write real absolute paths. With several tickets, start the agents of one step in the same message so they run side by side. Agents never run `BF` commands that record progress; you do, one at a time, after they return.

## Pipeline

After each step run `BF stage <KEY> <stage> "<what happened, one line>"`. That keeps the report current, so nothing is lost if the session ends. The user should always be able to open the report and see where things are.

**1. Open and read the ticket.** `BF open <KEY>` for every ticket, first, because it records the starting token count. Then follow `ROOT/skills/jira-ticket/SKILL.md` yourself, since connectors may not reach agents. Record `ticket-read` with `--title "<ticket title>"`.

**2. Ask: sync and branch.** Show each branch name (`fix/<KEY>-<title>`) and ask once for all tickets whether to fetch the latest base branch and create them. On yes: `BF branch <KEY> --title "..." --approved "<the user's words>"`. This creates the ticket's folder with the latest main checked out in it: `<work folder>/<KEY>/<project>`, or `.bugfix/worktrees/<KEY>` if no work folder is set. Each ticket has its own, so tickets cannot disturb each other or the user's open files.

**3. Refresh memory, once for all tickets.** Run `BF memory-sync`. If it lists anything to describe or recheck, start one agent with `project-memory` (first line `TICKET: shared`, memory writable) and wait for it; analysis relies on this. Then run `BF memory-done`. `BUSY` means another session is updating it: go on and read it, since the code has the last word anyway. For the very first build of a big project, read the "Big project" part of that skill first. Record `memory-fresh`.

**4. Analyze.** One `bug-analyzer` agent per ticket. It writes `analysis.md`. Record `analyzed`.

If one returns `NEEDS ANSWERS`, the ticket was too unclear to be sure which bug is meant. Show the user the possible bugs it found, in simple words, and ask which one it is, along with its other questions. Add their replies word for word to `ticket.md` under `### Answers from the user`, and start a new analyzer on that bug. Do not answer for them. If they do not know, suggest asking the reporter in Jira and record `blocked` with the open question. Other tickets carry on meanwhile.

**5. Explain and let the user choose.** For each ticket, in chat, short:
- what is wrong, in one or two everyday sentences, and why it happens (file and line)
- the 2-3 options, each with its good and bad side, the simplest one marked
- which one you recommend, and why not the others

Then ask which fix to use (AskUserQuestion, one question per ticket, recommended option first). No project code changes before this answer. If the analysis says the cause is not proven, say so and offer to dig further. If tickets need changes in the same files, tell the user they may conflict later. Write `decision.md` in the notes folder: the chosen fix, why, why each other option was not chosen, and what the user said. Record `fix-chosen`.

**6. Catch the bug with a test, then fix it.**

First start `bug-tester` with "Mode: catch the bug". It writes a test that fails because of the bug, before any fix exists, and saves the proof in `red-test.md`. Record `bug-caught`. If the test passes instead, the cause was misread: go back to step 4 and tell the user. `BF` refuses `fixing` until `red-test.md` exists.

Then start `bug-fixer` with the decision; its job is to turn that test green. Use several workers for one ticket only when the plan has parts in separate files that do not depend on each other; name each worker's files so they never overlap. One worker is right for most bugs. Record `fixing`.

**7. Test.** Start a separate `bug-tester` agent. On FAIL, record `tests-failed`, then send its evidence to a new `bug-fixer` and test again. `BF` counts the attempts. After `max_fix_attempts` (config, default 3) it says STOP: ask the user then, because repeated failure usually means the cause was misread. Suggest going back to analysis. On PASS record `tests-passed`.

**8. Review with fresh eyes.** Start a new `bug-reviewer` agent. Give it only the standard prompt: no summary of the fix, no opinion, no mention of the options. Record `reviewed` and tell the user in simple words what is done, what is missing, and what should have been done. If something is missing, ask whether to fix it (back to step 6, then test and review again) or accept it.

**9. Ask: commit, push, PR.** Follow `ROOT/skills/git-pr/SKILL.md`.

**10. Finish.** Follow "Close a ticket" in `ROOT/skills/ticket-report/SKILL.md`. Finish with one line per ticket: result, PR link, tokens used, report path.

## After a merge

Memory describes main, so a fix goes into it when its PR is merged, not when it is raised. There is no signal from GitHub: `BF merge-check` finds merges whenever you start, and the user may also just say "PROJ-123 is merged".

1. Tell the user which PRs are merged and ask once: may I fetch main and update the memory?
2. `BF merged <KEY> <KEY> --approved "<their words>"`. It checks the merge, fetches, puts the tickets' lessons into `lessons.md`, and refreshes the files, graph and marks. If the PR cannot be checked (no token, not GitHub) and the user says it is merged, add `--user-says`.
3. If it lists anything to describe, do as in step 3 of the pipeline, ending with `BF memory-done`.
4. Offer `BF cleanup <KEY>` for the ticket's checkout.

## Several tickets

All tickets only read the shared memory, so any number can run side by side, also in separate sessions. One session at a time writes to it, and a hook blocks the others. What a ticket learns goes into its own notes folder until its PR is merged. If an agent reports a wrong memory line, correct it in the next update.


Run each step for all tickets together, and gather questions into one message. A ticket that is blocked or slow must not hold up the others: record `blocked` with the reason, carry on, and return to it at the end.

If the Agent tool is not available, do the steps yourself in order, and tell the user that the review was not independent.

## Why git needs a yes each time

The user asked to be asked before anything touches git. Reading (`status`, `diff`, `log`, `blame`) is fine. For everything else name the exact action, wait for a clear yes, and pass their words to `--approved`. A yes to one step is not a yes to the next, and picking a fix is not a yes to commit. Never write `--approved` from your own assumption.
