# jira-bugfix

Jira ticket से PR तक का पूरा रास्ता, Claude Code के लिए: ticket पढ़ना, project की memory ताज़ा करना, bug समझाना, 2-3 fix में से आपसे चुनवाना, fix, test, नई नज़र से review, और आपकी हाँ के बाद commit और PR.

## Setup, एक-एक कदम

### कदम 1: कहाँ लगाना है

जहाँ आपका code है, plugin भी **उसी computer** पर लगेगा।

| आप कैसे काम करते हैं | plugin कहाँ रखें |
|---|---|
| Windows के VS Code से SSH होकर Linux पर | **Linux** पर: `~/.claude/skills/jira-bugfix` |
| Windows के VS Code से WSL में | **WSL** के अंदर: `~/.claude/skills/jira-bugfix` |
| सब कुछ Windows पर | `%USERPROFILE%\.claude\skills\jira-bugfix` |
| Mac या Linux | `~/.claude/skills/jira-bugfix` |

SSH में VS Code का Claude Code extension भी Linux वाली तरफ़ install होना चाहिए: Extensions में Claude Code पर **Install in SSH** दबाएँ।

### कदम 2: ज़रूरी चीज़ें जाँचें

VS Code का Terminal खोलें (SSH में यह Linux का ही terminal होता है):

```bash
git --version && python3 --version
```

Python 3.8 या नया चाहिए। Windows पर `python3` न मिले तो Microsoft Store से Python लगाएँ।

### कदम 3: Plugin रखें

`jira-bugfix.zip` को VS Code के Explorer में खींचकर छोड़ें (SSH में वह Linux पर पहुँच जाएगी)। फिर उसी folder के terminal में:

```bash
mkdir -p ~/.claude/skills && python3 -m zipfile -e jira-bugfix.zip ~/.claude/skills/
```

अब Claude Code का **नया session** खोलें और `/` दबाएँ। सूची में `jira-bugfix:bug-orchestrator` दिखना चाहिए।

### पुराना `fix-jira-ticket` skill हटाएँ

दोनों skills ticket number देखकर चलते हैं, इसलिए पुराना लगा रहा तो नए की जगह वह चल सकता है। पहले देखें कि वह किस रूप में लगा है:

```bash
claude plugin list
```

**अगर सूची में `fix-jira-ticket@synced` दिखे** (यानी वह आपके claude.ai account से आ रहा है):

1. इस computer पर बंद करें:

   ```bash
   claude plugin disable fix-jira-ticket@synced
   ```

   `claude` command न हो तो Claude Code में `/plugin` लिखें, **Installed** में `fix-jira-ticket` चुनें और उसे disable करें।
2. Claude Code का नया session खोलें। `/` दबाने पर `fix-jira-ticket` अब नहीं दिखना चाहिए।
3. हर जगह से हमेशा के लिए हटाना हो तो <https://claude.ai/customize> पर अपने skills या plugins में `fix-jira-ticket` खोलें, उसे बंद करें, फिर `...` से **Delete** चुनें। Page पर नाम थोड़े अलग हो सकते हैं।

**अगर सूची में न हो, पर `/` में दिखे** (यानी folder हाथ से रखा गया था), तो देखें कि वह कहाँ है:

```bash
ls -d ~/.claude/skills/fix-jira-ticket .claude/skills/fix-jira-ticket
```

जो path मिले, सिर्फ़ उसी folder को VS Code के Explorer या file manager से delete करें।

वापस चालू करना हो (जब तक account से delete न किया हो):

```bash
claude plugin enable fix-jira-ticket@synced
```

`analyze-issue` को हटाना ज़रूरी नहीं है: वह बिना Jira ticket वाले errors के लिए है।

### कदम 4: Tokens बनाएँ

- **Jira:** <https://id.atlassian.com/manage-profile/security/api-tokens> पर **Create API token**।
- **GitHub:** Settings → Developer settings → Fine-grained tokens। सिर्फ़ अपना project चुनें, और **Contents** व **Pull requests** को **Read and write** दें।

### कदम 5: एक JSON file में सारी settings भरें

```bash
python3 ~/.claude/skills/jira-bugfix/scripts/bugfix.py config
```

यह `~/.jira-bugfix/config.json` बनाता है (Windows: `%USERPROFILE%\.jira-bugfix\config.json`)। उसे VS Code में खोलकर भरें:

```bash
code ~/.jira-bugfix/config.json
```

भरने के बाद वह कुछ ऐसी दिखेगी:

```json
{
  "jira": {
    "url": "https://yourcompany.atlassian.net",
    "email": "you@company.com",
    "token": "आपका Jira token"
  },
  "git": {
    "token": "आपका GitHub token"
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
    "report_language": "Hindi",
    "max_fix_attempts": 3,
    "triage_limit": 5,
    "triage_fetch": false
  }
}
```

| Setting | क्या भरें |
|---|---|
| `jira` | Jira का address, आपका email और token |
| `git.token` | GitHub का token |
| `paths.work` | हर ticket का अलग folder यहाँ बनेगा |
| `paths.memory` | project की समझ (mental model) और graph यहाँ रहेंगे; project के बाहर रखें |
| `paths.pr_template` | आपके PR format की `.md` file; हर PR में ताज़ा पढ़ी जाती है |
| `paths.python` | project के virtual environment का folder। Tests इसी Python से चलेंगे। Python project न हो तो खाली छोड़ें |
| `projects` | `repo` में git का `https://` address। Code पहले से computer पर है तो उसकी जगह `folder` में path |
| `options` | रिपोर्ट की भाषा, कितनी बार fix की कोशिश हो, और अपने-आप वाली रिपोर्ट की सीमाएँ |

**एक से ज़्यादा projects** हों तो `projects` में एक और `{ ... }` block जोड़ें। किसी project का Python या folder अलग हो तो उसी के block में `"python"`, `"work"`, `"memory"` या `"pr_template"` लिख दें।

Save करके वही `config` command दोबारा चलाएँ। वह बताएगी कि क्या भरा है और कहाँ गलती है; tokens नहीं दिखाती।

**Tokens कभी chat में न लिखें।** Claude को यह file खोलने से रोका गया है; सिर्फ़ script इसे पढ़ती है। Tokens के अलावा बाकी settings आप Claude से भी बदलवा सकते हैं, जैसे "memory का folder ~/new-place कर दो"।

### कदम 6: पहला ticket दें

Claude Code में लिखें:

```text
PROJ-123 fix करो
```

पहली बार वह project clone करने की इजाज़त माँगेगा, बाकी सब JSON से लेगा।

### कदम 7: आगे से काम का folder खोलें

VS Code में `my-bugs` folder खोलें। वह ऐसा दिखेगा:

```text
my-bugs/
  TODAY.md             आपके सब tickets की एक page वाली रिपोर्ट
  _main/shop/          project की मुख्य copy
  PROJ-123/
    PROJ-123.md        इस bug की पूरी रिपोर्ट
    shop/              main से ताज़ा checkout, इसी bug की branch पर
  PROJ-124/
    ...
```

रिपोर्ट को चित्रों के साथ देखने के लिए file खोलकर `Ctrl+Shift+V` दबाएँ। चित्र की जगह code दिखे तो **Markdown Preview Mermaid Support** extension लगाएँ।

Project की समझ (mental model) और graph आपके दिए memory folder में रहते हैं। हर Jira ticket इसी **एक** जगह से पढ़ता है और नया ticket शुरू होने पर इसी को main से update करता है:

```text
project-memory/
  shop/
    INDEX.md           यहाँ से शुरू करें: project क्या है, कैसे जुड़ा है, क्या मौजूद नहीं है
    graph.md           modules का चित्र: कौन किसे इस्तेमाल करता है
    graph.json         वही graph, हर file और function के लिए (Claude के लिए)
    modules/           हर folder की files का काम
    lessons.md         पुराने bugs से मिली सीख
```

जगह बदलनी हो तो JSON में `paths.memory` बदल दें; पुरानी memory साथ चली जाएगी।

**कई tickets साथ चलें तो** टकराव नहीं होता: tickets इस folder को सिर्फ़ पढ़ते हैं, और एक वक्त पर एक ही session इसमें लिख सकता है। हर ticket के अपने notes अलग रहते हैं।

**PR merge होने पर** वह fix और उसकी सीख memory और graph में जुड़ते हैं। Claude इसे अगला ticket शुरू करते समय खुद पहचानता है, या आप लिखें `PROJ-123 merge हो गया`। Main से नया code लाने से पहले वह आपसे पूछेगा।

### कदम 8 (चाहें तो): रिपोर्ट अपने-आप बने

इसके लिए `claude` command terminal में चलनी चाहिए और उसमें एक बार sign in किया होना चाहिए।

- **अपने computer पर:** Claude से कहें "computer चालू होते ही मेरे tickets की रिपोर्ट बनाओ"। वह पूछकर login पर चलने वाली entry लगा देगा।
- **SSH वाले Linux पर:** वहाँ login screen नहीं होती, इसलिए समय तय करना बेहतर है। `crontab -e` खोलकर यह line जोड़ें (सोमवार से शुक्रवार, सुबह 8:40):

```text
40 8 * * 1-5 bash -lc 'cd ~/my-bugs && python3 ~/.claude/skills/jira-bugfix/scripts/startup.py run'
```

हर बार नए या बदले हुए tickets पर ही tokens लगते हैं, एक बार में ज़्यादा से ज़्यादा 5।

### कुछ न चले तो

| दिक्कत | क्या करें |
|---|---|
| Skill सूची में नहीं दिखता | SSH में देखें कि folder Linux पर रखा है; नया session खोलें |
| "not valid JSON" | बताई गई line और उससे ऊपर वाली देखें: अक्सर comma छूटा या ज़्यादा होता है। Windows के path में `/` लिखें |
| Jira `401` | JSON में Jira का email या token गलत है, या token की तारीख निकल गई |
| Git clone या push रुकता है | Address `https://` वाला है? Token में **Contents: write** है? |
| PR नहीं बना | Token में **Pull requests: write** दें। GitLab और Bitbucket पर branch push होगी, PR खुद खोलना होगा |
| अपने-आप वाली रिपोर्ट नहीं बनी | `_main/<project>/.bugfix/triage.log` देखें |

## चलाना

| आप लिखें | क्या होगा |
|---|---|
| `PROJ-123 fix करो` | एक ticket, शुरू से अंत तक |
| `PROJ-123 PROJ-124 PROJ-130 fix करो` | तीनों साथ, हर एक अपनी branch और project की अलग copy में |
| `मुझे कौन से tickets assigned हैं?` | सब tickets की आसान रिपोर्ट, चित्र के साथ; code नहीं बदलता |
| `यह रिपोर्ट computer चालू होते ही अपने-आप बने` | login पर चलने वाली setup, आपसे पूछकर |
| `cart_total बदलूँ तो किस पर असर पड़ेगा?` | dependency graph से जवाब |
| `PROJ-123 में कितने tokens लगे?` | रिपोर्ट से जवाब |
| `PROJ-123 merge हो गया` | memory और graph main से update |

## रास्ता, और आप कहाँ हाँ कहते हैं

```mermaid
graph TD
  A["1. Jira ticket पढ़ना"] --> Q1{"आपकी हाँ: main से sync और branch"}
  Q1 --> B["2. Memory और graph ताज़ा करना"]
  B --> C["3. Bug का analysis"]
  C -->|"ticket साफ़ नहीं"| Q0{"संभावित bugs की सूची: आप बताएँ कौन सा"}
  Q0 --> C
  C --> Q2{"आप चुनें: कौन सा fix"}
  Q2 --> T["4. Test जो bug को पकड़े (अभी fail)"]
  T --> D["5. Fix"]
  D --> E["6. अलग tester"]
  E -->|"fail, 3 बार तक"| D
  E -->|"pass"| F["7. बिल्कुल नया reviewer"]
  F -->|"कुछ छूटा"| D
  F --> Q3{"आपकी हाँ: commit, push, PR"}
  Q3 --> G["8. PR और रिपोर्ट"]
```

Git का कोई command सीधे चलाने की कोशिश हो, तो एक hook बीच में आकर permission माँगता है। यह सिर्फ़ उन projects में चलता है जहाँ `.bugfix` folder है।

## Files (`_main/<project>/.bugfix/` में, git से छिपी हुई)

| File | क्या है |
|---|---|
| `reports/PROJ-123.md` | पूरी कहानी: issue, सारे विकल्प और कारण, बदली हुई lines, tests, review, tokens, बातचीत |
| `reports/TODAY.md` | assigned tickets की एक page वाली रिपोर्ट (काम के folder में भी, सबसे ऊपर) |
| memory folder | project की समझ: हर file का काम, graph, क्या मौजूद नहीं है, पुराने bugs की सीख। जगह JSON के `paths.memory` से; खाली हो तो `.bugfix/memory/` |

`.bugfix` आपके computer पर ही रहता है। Cloud session में container के साथ मिट जाता है, इसलिए इसे अपने computer वाले Claude Code में चलाएँ।

रिपोर्ट में chat की बातचीत भी होती है, इसलिए किसी को भेजने से पहले एक बार देख लें।

## कौन सा skill क्या करता है

`bug-orchestrator` सबको चलाता है। बाकी अलग से भी चल सकते हैं: `jira-ticket`, `project-memory`, `bug-analyzer`, `bug-fixer`, `bug-tester`, `bug-reviewer`, `git-pr`, `ticket-report`, `ticket-triage`।
