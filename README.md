# jira-bugfix

A Claude Code plugin that takes a Jira ticket all the way to a pull request: it reads the ticket, refreshes its memory of the project, explains the bug, lets you choose between 2-3 fixes, fixes it, tests it, and has it reviewed with fresh eyes. It commits and opens the PR only after you say yes.

## Setup, step by step

### Step 1: Where to install it

Install the plugin on **the same computer** as your code.

| How you work | Where the plugin goes |
|---|---|
| VS Code on Windows, connected to Linux over SSH | On **Linux**: `~/.claude/skills/jira-bugfix` |
| VS Code on Windows, using WSL | Inside **WSL**: `~/.claude/skills/jira-bugfix` |
| Everything on Windows | `%USERPROFILE%\.claude\skills\jira-bugfix` |
| Mac or Linux | `~/.claude/skills/jira-bugfix` |

With SSH, the Claude Code extension for VS Code must also be installed on the Linux side: in Extensions, click **Install in SSH** on Claude Code.

### Step 2: Check what you need

Open the Terminal in VS Code (over SSH, this is the Linux terminal):

```bash
git --version && python3 --version
```

You need Python 3.8 or newer. If `python3` is not found on Windows, install Python from the Microsoft Store.

### Step 3: Install the plugin

**From GitHub:**

```bash
git clone https://github.com/Manishk9016/jira-bugfix.git ~/.claude/skills/jira-bugfix
```

**Or from the zip:** drag `jira-bugfix.zip` into the VS Code Explorer (over SSH, this copies it to Linux). Then, in a terminal in that folder:

```bash
mkdir -p ~/.claude/skills && python3 -m zipfile -e jira-bugfix.zip ~/.claude/skills/
```

Now open a **new session** in Claude Code and type `/`. You should see `jira-bugfix:bug-orchestrator` in the list.

### Remove the old `fix-jira-ticket` skill

Skip this if you never had it. Both skills react to a ticket number, so if the old one stays, it may run instead of the new one. First check how it is installed:

```bash
claude plugin list
```

**If the list shows `fix-jira-ticket@synced`** (it comes from your claude.ai account):

1. Turn it off on this computer:

   ```bash
   claude plugin disable fix-jira-ticket@synced
   ```

   If you don't have the `claude` command, type `/plugin` in Claude Code, choose `fix-jira-ticket` under **Installed**, and disable it.
2. Open a new Claude Code session. `fix-jira-ticket` should no longer appear when you type `/`.
3. To remove it everywhere for good, open `fix-jira-ticket` among your skills or plugins at <https://claude.ai/customize>, turn it off, then choose **Delete** from the `...` menu. The names on the page may differ slightly.

**If it is not in that list but does appear under `/`** (the folder was copied in by hand), find where it is:

```bash
ls -d ~/.claude/skills/fix-jira-ticket .claude/skills/fix-jira-ticket
```

Delete only the folder it finds, using the VS Code Explorer or your file manager.

To turn it back on (unless you deleted it from your account):

```bash
claude plugin enable fix-jira-ticket@synced
```

You don't need to remove `analyze-issue`: it is for errors that have no Jira ticket.

### Step 4: Create the tokens

- **Jira:** click **Create API token** at <https://id.atlassian.com/manage-profile/security/api-tokens>.
- **GitHub:** Settings → Developer settings → Fine-grained tokens. Select only your project, and set **Contents** and **Pull requests** to **Read and write**.

### Step 5: Put all your settings in one JSON file

```bash
python3 ~/.claude/skills/jira-bugfix/scripts/bugfix.py config
```

This creates `~/.jira-bugfix/config.json` (on Windows: `%USERPROFILE%\.jira-bugfix\config.json`). Open it in VS Code and fill it in:

```bash
code ~/.jira-bugfix/config.json
```

When filled in, it looks something like this:

```json
{
  "jira": {
    "url": "https://yourcompany.atlassian.net",
    "email": "you@company.com",
    "token": "your Jira token"
  },
  "git": {
    "token": "your GitHub token"
  },
  "paths": {
    "work": "~/my-bugs",
    "memory": "~/project-memory",
    "pr_template": "~/pr-template.md",
    "python": "~/envs/shop"
  },
  "projects": [
    {
      "repo": "https://github.com/yourcompany/shop.git",
      "base_branch": "main",
      "setup_command": "",
      "test_command": ""
    }
  ],
  "options": {
    "report_language": "English",
    "max_fix_attempts": 3,
    "triage_limit": 5,
    "triage_fetch": false
  }
}
```

| Setting | What to enter |
|---|---|
| `jira` | Your Jira address, email and token |
| `git.token` | Your GitHub token |
| `paths.work` | Each ticket gets its own folder here |
| `paths.memory` | Where the project's mental model and graph are kept; choose a folder outside the project |
| `paths.pr_template` | The `.md` file with your PR format; it is read again for every PR |
| `paths.python` | The folder of the project's virtual environment. Tests run with this Python. Leave it empty if it is not a Python project |
| `projects` | `repo` is the `https://` git address. If the code is already on this computer, put its path in `folder` instead |
| `options` | The language of the reports, how many times to try a fix, and the limits for the automatic report |

**For more than one project**, add another `{ ... }` block to `projects`. If a project needs its own Python or folders, put `"python"`, `"work"`, `"memory"` or `"pr_template"` in its block.

Save the file and run the same `config` command again. It shows what is filled in and points out mistakes, without showing the tokens.

**Never type tokens in the chat.** Claude is blocked from opening this file; only the script reads it. You can ask Claude to change any setting except the tokens, for example "change the memory folder to ~/new-place".

### Step 6: Give it your first ticket

In Claude Code, type:

```text
fix PROJ-123
```

The first time, it asks for permission to clone the project. It takes everything else from the JSON file.

### Step 7: From now on, open the work folder

Open the `my-bugs` folder in VS Code. It looks like this:

```text
my-bugs/
  TODAY.md             one-page report on all your tickets
  _main/shop/          the main copy of the project
  PROJ-123/
    PROJ-123.md        the full report for this bug
    shop/              a fresh checkout from main, on this bug's own branch
  PROJ-124/
    ...
```

To see a report with its diagrams, open the file and press `Ctrl+Shift+V`. If you see code instead of a diagram, install the **Markdown Preview Mermaid Support** extension.

The project's mental model and graph are kept in the memory folder you chose. Every Jira ticket reads from this **one** place, and it is updated from main when a new ticket starts:

```text
project-memory/
  shop/
    INDEX.md           start here: what the project is, how it fits together, what does not exist
    graph.md           diagram of the modules: what uses what
    graph.json         the same graph for every file and function (for Claude)
    modules/           what the files in each folder do
    lessons.md         lessons from earlier bugs
```

To move it, change `paths.memory` in the JSON file; the existing memory moves along.

**Several tickets at once** do not conflict: tickets only read this folder, and only one session at a time can write to it. Each ticket keeps its own separate notes.

**When a PR is merged**, the fix and its lesson are added to the memory and graph. Claude notices the merge when you start your next ticket, or you can type `PROJ-123 is merged`. It asks you before fetching new code from main.

### Step 8 (optional): Get the report automatically

For this, the `claude` command must work in your terminal, and you must have signed in with it once.

- **On your own computer:** tell Claude "make a report of my tickets whenever the computer starts". After asking you, it adds an entry that runs when you log in.
- **On Linux over SSH:** there is no login screen, so a fixed time works better. Run `crontab -e` and add this line (Monday to Friday, 8:40 am):

```text
40 8 * * 1-5 bash -lc 'cd ~/my-bugs && python3 ~/.claude/skills/jira-bugfix/scripts/startup.py run'
```

Tokens are used only for new or changed tickets, at most 5 per run.

### If something does not work

| Problem | What to do |
|---|---|
| The skill is not in the list | Over SSH, check that the folder is on Linux; open a new session |
| "not valid JSON" | Look at the line it names and the one above: usually a comma is missing or there is one too many. Use `/` in Windows paths |
| Jira `401` | The Jira email or token in the JSON file is wrong, or the token has expired |
| Git clone or push fails | Does the address start with `https://`? Does the token have **Contents: write**? |
| The PR was not created | Give the token **Pull requests: write**. On GitLab and Bitbucket the branch is pushed, but you open the PR yourself |
| The automatic report was not made | Look in `_main/<project>/.bugfix/triage.log` |

## Using it

| You type | What happens |
|---|---|
| `fix PROJ-123` | One ticket, from start to finish |
| `fix PROJ-123 PROJ-124 PROJ-130` | All three at once, each on its own branch in its own copy of the project |
| `which tickets are assigned to me?` | A simple report on all your tickets, with a diagram; no code is changed |
| `make this report whenever the computer starts` | Sets it up to run at login, after asking you |
| `what is affected if I change cart_total?` | An answer from the dependency graph |
| `how many tokens did PROJ-123 use?` | An answer from the report |
| `PROJ-123 is merged` | Updates the memory and graph from main |

## The steps, and where you say yes

```mermaid
graph TD
  A["1. Read the Jira ticket"] --> Q1{"Your yes: sync with main and create a branch"}
  Q1 --> B["2. Refresh the memory and graph"]
  B --> C["3. Analyze the bug"]
  C -->|"ticket is unclear"| Q0{"List of possible bugs: you say which one"}
  Q0 --> C
  C --> Q2{"You choose the fix"}
  Q2 --> T["4. A test that catches the bug (fails for now)"]
  T --> D["5. Fix"]
  D --> E["6. Separate tester"]
  E -->|"fails, up to 3 times"| D
  E -->|"passes"| F["7. Reviewer with a completely fresh start"]
  F -->|"something is missing"| D
  F --> Q3{"Your yes: commit, push, PR"}
  Q3 --> G["8. PR and report"]
```

If a git command that changes something is run directly, a hook steps in and asks for your permission. It does this only in projects that have a `.bugfix` folder.

## Files (in `_main/<project>/.bugfix/`, hidden from git)

| File | What it is |
|---|---|
| `reports/PROJ-123.md` | The whole story: the issue, all options and reasons, changed lines, tests, review, tokens and conversation |
| `reports/TODAY.md` | One-page report on your assigned tickets (also at the top of the work folder) |
| memory folder | What is known about the project: what each file does, the graph, what does not exist, and lessons from earlier bugs. Its place comes from `paths.memory` in the JSON file; if that is empty, it is `.bugfix/memory/` |

`.bugfix` stays on your computer. In a cloud session it is lost along with the container, so run this in Claude Code on your own computer.

Reports include the chat conversation, so look through one before you send it to anyone.

## What each skill does

`bug-orchestrator` runs all the others. You can also use them on their own:

| Skill | What it does |
|---|---|
| `jira-ticket` | Reads a ticket from Jira |
| `project-memory` | Keeps the project's mental model and graph up to date |
| `bug-analyzer` | Explains the bug and suggests fixes |
| `bug-fixer` | Makes the fix you chose |
| `bug-tester` | Tests the fix |
| `bug-reviewer` | Compares the fix with the ticket, with fresh eyes |
| `git-pr` | Creates the branch, commit and PR, after your yes |
| `ticket-report` | Writes the report for each ticket |
| `ticket-triage` | Makes the report on all your assigned tickets |
