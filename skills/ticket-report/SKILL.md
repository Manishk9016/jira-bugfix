---
name: ticket-report
description: Shows, refreshes or closes the per-ticket report file in .bugfix/reports, which holds the issue, options, decision, code changes, tests, review, conversation and token usage. Use when the user asks what happened on a ticket fixed with this plugin, how many tokens a bug used, or for an overview of all bug tickets.
---

# Ticket report

`BF` = `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bugfix.py"`.

- All tickets: `BF status`.
- One ticket: `BF render <KEY>` refreshes and prints the path of `.bugfix/reports/<KEY>.md`. Send the file if a tool for that exists, and answer the actual question from it in a few lines.

The report is generated from `.bugfix/tickets/<KEY>/` (`ticket.md`, `analysis.md`, `decision.md`, `red-test.md`, `changes.md`, `tests.md`, `review.md`, `pr.md`). To correct something, edit the note and render again; edits to the report itself are lost.

The conversation and token numbers come from Claude Code's own session log. Report them as they are. If the log was not found, say so and never estimate. The conversation section holds whatever was typed in chat, so suggest a look through it before the file is shared.

## Close a ticket

1. If several workers wrote `changes-<part>.md`, merge them into `changes.md`.
2. Write `lesson.md` in the ticket's notes folder: two or three lines that would help with the next bug, namely the cause, the files, the trap. It goes into the shared memory, together with the fix, once the PR is merged. Tell the user that they can say "<KEY> is merged", or that the next ticket will notice it.
3. `BF stage <KEY> done "<one-line result>"`, which writes the final token count.
4. Tell the user the result, the tokens used, and the path. When several tickets shared the session, say that the per-ticket number is an estimate.
