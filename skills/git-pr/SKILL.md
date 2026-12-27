---
name: git-pr
description: Commits a finished ticket on its own branch, pushes it and opens a pull request with a short, simple description in the user's PR template, always asking first. Used by bug-orchestrator at the end; use directly when the user wants to commit, push or raise a PR for a ticket fixed with this plugin, or to set or change the PR template.
---

# Commit and PR

Every step here changes git or GitHub, so the user sees exactly what will happen and says yes first.

`BF` = `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bugfix.py"`.

## Prepare

1. `BF changes <KEY>` lists the changed files. Leave out anything that does not belong to the fix (logs, build output, local config) and never include secrets.
2. Write the commit message to `commit.txt` in the notes folder. Follow the style in `git log --oneline -15`. Otherwise use `<KEY>: <what is fixed>`, a blank line, and one or two lines on why. Add attribution lines only if the session's instructions ask for them.
3. Run `BF pr-template` for every PR. It reads the template fresh from the path the user gave, so never reuse one you remember, and never swap in another if the file is missing: ask for the right path. Fill it in and save it as `pr-body.md` in the notes folder:
   - Keep its headings and order. Replace each `{...}` hint, and leave none behind.
   - Write the description and the fixes in the simplest words, as if to someone who has never seen this code: short sentences, no jargon, no function names unless the reader needs them. Say what went wrong for the user, what happens now, and the impact. A reader should need under a minute.
     - Not: "Refactored apply_discount to normalise the percent operand and clamp to the upper bound."
     - But: "10% off 200 gave 190. Now it gives 180."
   - Say only what the notes support. Mention open points from the review.
   - Use the template's language, or English if it has none.

If the output says the user has given no path, ask once whether they have a template, and set it with `BF set pr_template <path>`.

## Ask

Show, per ticket: branch and target branch, files, commit message, PR title and description. Then ask one clear question with these choices: commit, push and open the PR / only commit / change something first. For several tickets, let the user answer per ticket.

The files must not change between the yes and the commit. If they do, ask again.

## Do

```bash
BF commit <KEY> --message-file <commit.txt> --files <file> <file> --approved "<the user's words>"
BF pr <KEY> --title "<KEY>: <short title>" --body-file <pr-body.md> --approved "<the user's words>"
```

Run only what they agreed to. List a deleted file by its path too. If the branch was pushed but no PR was opened (no `gh` and no usable `GIT_TOKEN`), open it with a GitHub connector, or give the user the compare link, then run `BF pr-url <KEY> <url>`.

Never force-push, merge, or push to the base branch. If a commit hook or push fails, show the error and ask; do not skip hooks.

After the PR is merged, follow "After a merge" in the `bug-orchestrator` skill: it updates the shared memory. `BF cleanup <KEY> --approved "..."` then removes the ticket's checkout and keeps the branch.
