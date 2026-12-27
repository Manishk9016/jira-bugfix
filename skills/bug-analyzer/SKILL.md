---
name: bug-analyzer
description: Finds the proven root cause of a Jira bug in the code using project memory and the dependency graph, explains it in the simplest words, and compares 2-3 possible fixes. Used by bug-orchestrator; use directly when the user wants a ticket analyzed or fix options compared, without changing code.
---

# Analyze a bug

Goal: a cause you can prove, and options the user can choose from without reading code. Do not change project files here, except a throwaway reproduction that you remove afterwards.

`BF` = `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bugfix.py"`, or the command you were given.

## Is the ticket clear enough?

Read `ticket.md` and check that you know what should happen, what happens instead, and where. If something is missing or contradicts itself, look for the answer first in the comments, memory and code.

If it still does not say which bug is meant, do not pick one and carry on as if it were certain. Find out what the bug **could** be and let the user recognise it:

1. Take every clue there is (words in the title, feature, customer, time) and find the matching part of the code through memory and the graph.
2. Look there for real defects that would produce such a complaint. Confirm each by reading the code or by a quick throwaway run.
3. Write `analysis.md` with only these parts: `### In the simplest words` (what is unclear, and your best guess, called a guess), `### Possible bugs`, and `### Open questions` (at most three, each with likely answers and what depends on it).

```markdown
### Possible bugs
| # | What the user would see | Where (`file:line`) | Really in the code? | How well it fits the ticket |
|---|---|---|---|---|
```

List two to four, best fit first, and only ones you found in the code. If you found none, say so. Start the final message with `NEEDS ANSWERS`, then the possible bugs and the questions. Working directly with the user, ask them and wait. In an unattended run, stop there too; the report carries the questions.

When a missing detail changes nothing about the cause or the fix, just note it and go on.

## Find the cause

In a large project the skill lies in reading little and reading the right thing.

1. Read `ticket.md` in the notes folder. State in one sentence what should happen and what happens instead.
2. Read memory: `INDEX.md`, `lessons.md` (has something like this happened before?), then only the module notes that match.
3. Pick the place where the symptom shows: error text, endpoint, screen, log line, job. Search for the exact text first.
4. Walk from the symptom back to where the wrong value or decision is born. `BF graph <name>` gives the neighbours. Read those functions, not whole folders.
5. Reproduce it with the smallest test or script, run in the worktree (with the "python for this project" from `BF config`, if set). A failing reproduction is the best proof, and becomes the regression test.
6. If it used to work, use history: `git log -S'<code>'`, `git blame`, `git log -- <file>`. The commit that introduced it explains the intent you must not break.
7. Test your explanation. Does it account for every symptom, including when the bug does NOT appear? Try to disprove it once.
8. Search for the same mistake elsewhere.
9. Measure the reach: who uses the code you would change (graph, plus a search for dynamic use), saved data, public APIs, other services.

No worktree (triage before any branch exists)? Read the base branch with `git show <ref>:<path>` and `git grep <text> <ref>`, because the user's checkout may be on another branch. Do not run the project's code; the certainty is then at most "likely" unless the code alone proves it.

If `analysis.md` already exists from triage, check it against the current code and extend it rather than starting over.

If you cannot prove the cause, say "not proven", list the likely causes in order, and name what would settle it. A guess presented as fact costs more than an honest gap.

## Compare fixes

Give two or three options that really differ, such as where to fix it, or a small guard now against repairing the source. If only one sensible fix exists, say so instead of inventing weak ones. Prefer the smallest change that removes the cause; hiding the symptom is an option only when it is labelled as that.

## Write `analysis.md` in the notes folder

Someone who does not know this code should understand the first two parts. Keep these headings in English exactly as they are, even when the text is in another language: the daily overview finds them by name.

```markdown
### In the simplest words
2-4 short sentences, with an everyday comparison if it helps.

### Picture
A small Mermaid flowchart (`graph TD`, 4-8 boxes) of the steps from the user's action to the wrong result, with the broken step marked. Everyday words, every label in double quotes, and end with `style <id> fill:#ffd6d6,stroke:#c00,color:#000` for the broken one.

### Why it happens
The chain from cause to symptom, with `file:line`.
**Proof:** reproduction and its output, or the evidence. **Certainty:** proven / likely / not proven

### Who and what is affected
Users, features, data. The same mistake elsewhere, if any.

### Fix options
| | Option A (simplest) | Option B | Option C |
|---|---|---|---|
| What we change | | | |
| Files | | | |
| Good | | | |
| Bad | | | |
| Risk | low/medium/high | | |

### Recommendation
Which one and why. Then one line for each other option: why not.

### Plan for the recommended fix
Steps with files. Parts that could be done separately, if any.

### How to test it
One check per acceptance criterion, the regression test, and existing tests that cover the reach.

### Open questions
```

Final message: the simple explanation, the options in one line each, the recommendation, the certainty, and open questions.
