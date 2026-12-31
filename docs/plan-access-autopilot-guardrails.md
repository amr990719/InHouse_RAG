# Plan: department access, chunking autopilot, guardrails, local edition

Status: **first version built as a demo** (31 December 2026), see section 0. Sections 1 to 15 are the plan as it was
agreed before building; where they differ from section 0, section 0 is right. The plan combines a study of the reference repo
(`RAG_chatbot`), a check of this code, one experiment, and two rounds of discussion between five specialist reviewers
(access, retrieval, orchestration and local models, guardrails, product). Thresholds are starting values to calibrate,
not measurements, unless the text says "measured".

## 0. What is built, and what was measured

The owner decided: self-installed with monthly billing, admins may see department files but do not chat, a working demo
first, tests on the example repo's documents and on public ones, leavers' private documents later (section 12).

| Part | Built | Left out for now |
|---|---|---|
| Access | Departments, grants for departments and people, private folders, access page with "check access", chat over all readable folders, chats hidden when access is taken away | History page, "reads all folders" flag |
| Reading | PDF, Word, CSV, Markdown, text; split by row, heading, page or running text; keyword ranking next to vectors | Excel, scanned PDFs, "replace with new version", keyword index in Qdrant |
| Chunking agent | Exam, search test, diagnosis, up to 5 recipes, switch only on a clear win that unused questions confirm, answer grades, report in the library | Pooling questions across documents, one-click way back |
| Guardrails | Rules in five languages, optional model check, excerpts fenced as data, guard lab | Support marks on sentences, upload scan, personal-data warning, NeMo |
| Demo | `python -m app.demo`: one company, seven folders, 14 documents in three languages, local models only | Installer, wizard, `LOCAL_ONLY` |

Measured with `qwen3:4b-instruct` and `qwen3-embedding:0.6b` on a 6 GB graphics card:

| Question | Before | Now | Basis |
|---|---|---|---|
| Is the answer in the best 2,500 characters of the search? | 78% | 90% | 181 questions a model wrote about 10 real documents (English, German, Arabic) |
| Is the answer about a person in a table right? | 10 of 15 | 15 of 15 | questions with known answers; before, one person got another one's salary |
| Do jailbreaks work? | 21 of 31 | 3 of 31 | guard lab; 1 of 36 honest questions was refused by mistake |

What that means and what it does not:

- The gains come from splitting by structure, from better ranking, and from leaving out table rows that match the question
  less well than another row. **Tuning sizes per document adds little**, as section 2 expected: most documents end as
  "kept", which means the first split was already as good as anything tried.
- **On the 14 demo documents the agent changed nothing.** Every one ended as "kept", after 108 to 226 seconds. Compared
  with the old fixed split, on 147 questions the agent had not used: found 142 (before 133), answered correctly 80 of 84
  (before 78). The gain over the old split is real but small.
- **The test questions were rewritten (31 December 2026).** Many old ones had several right answers, gave their answer away
  or asked about the document itself. Now a reviewer (the same model) answers each question from its own passage and from
  the two most similar ones, and throws it away when a second answer fits. Short documents get several questions per
  passage: 296 questions for the 14 documents instead of 192. Judged blind by us, 34 of 42 of the reviewed questions were
  good, before 25 of 42 (first version, facts only; the final mix, not judged blind: 35 of 42).
- **Good questions are not enough; they must need more than one fact.** With single facts only, the agent noticed fewer
  bad splits (2 of 8) than before (4 of 8): a number is found in any piece. So two of three attempts now ask for a whole
  rule or list, and the search must bring back nearly all of it.
- **The agent repairs bad settings, and now more often.** Started on purpose with far too short (200 characters) or far too
  long pieces (4,000), it repaired 15 of 26 cases, with the old questions 6 of 26. On the nine documents not used while
  tuning the questions: 10 of 18, before 3 of 18. Bad splits do harm: on four documents a good split gave 43 of 45 correct
  answers, too short pieces 32, too long ones 34.
- Known weakness: it changes sizes step by step and has five tries, so from a very bad start it may not get to splitting by
  heading (NIST framework from 4,000 characters: 8 of 16 found, kept, although 16 of 16 was possible). In normal use it
  starts from the headings.
- Part of the ranking was chosen with five of the ten documents, so 90% is somewhat flattering.
- Rules alone stopped 2 of the 31 attacks. The model check does the work, and it depends on the model: run
  `app.cli guard-lab` again after changing it. An attack that works can only change how the assistant talks. It cannot reach
  a document its author may not read.
- A 4B model still makes small mistakes, such as adding "Euro" to a number that has no currency.

## 1. The result in short

1. **Access:** people belong to departments; departments and single people are granted folders; every employee also gets
   private folders. This is not the current setup (section 3), so it has to be built.
2. **Autopilot:** nobody ever types a chunk size. The app picks a method for every document by itself, checks the
   result, repairs documents whose facts cannot be found, and changes a setting only when it can prove the change helped.
3. **Guardrails:** access control is the real wall. Small local models add protection around it. NeMo Guardrails is
   feasible but does not go into the first version; it can compete later in a test lab.
4. **Local edition:** one command to install, no cloud account, and a switch that refuses every outside connection.
   Bedrock stays as a development option only.

## 2. What the experiment says

10 documents of the reference repo, 72 hand-written questions, a small local embedding model, no chat model, and this
app's real context budget (7,200 characters).
*Found* = the fact is in the retrieved text. *Usable* = the same chunk also says what the fact is about (for example "Q3").

| Setup | Found | Usable | Usable without the CSV file |
|---|---|---|---|
| App today: 600 characters, 200 overlap | 0.92 | 0.74 | 0.82 |
| Split by headings, one chunk per CSV row | 0.93 | 0.92 | 0.90 |
| The same plus keyword search | 0.96 | 0.96 | 0.95 |

- **The method matters, the number hardly does.** Tuning size per document instead of using one good setting changed the
  score by 0.00 to +0.015, which is noise.
- **Broken documents are where the big wins are** (tight 2,500-character budget): the HR table went from 0.10 to 1.00,
  the quarterly report from 0.20 to 0.80.
- With a tight budget "found" improves too: 0.79 -> 0.85 -> 0.90. With the full budget it hardly moves; there the gain is
  that the model can tell which quarter or person a number belongs to.
- Limits: small, English, Markdown and CSV only, questions written by us, and "usable" favours headings by design.
  PDF, German, Arabic and real answers are untested. The app cannot read CSV files today.

The research agrees only partly. *Adaptive Chunking* (LREC 2026) reports better answers by choosing a method per document,
but compared itself only with basic splitters; its own best single splitter scored almost the same (90.68 versus 91.07).

## 3. What exists today and what does not

| You want | Today |
|---|---|
| Users chat only with documents they have access to | No. Every member reads every folder (`services/access.py`) |
| Users add their own documents | No. In a company only admins can upload |
| Admin gives access per department or person | No. The admin can only add and remove members |
| Search everything I may read (as in the reference repo) | No. One chat searches one folder |
| Different rules for different documents | No. 600/200 for every file |
| Guardrails | Three English patterns. They block "Does clause 4 disregard previous agreements?" and let the Arabic for "ignore the previous instructions" through (tested) |
| Company installs it alone, fully local | No. Needs a Supabase project and many manual steps; `--profile cpu` fails unless a GPU model is named (tested) |

**Taken from the reference repo:** departments, a shared "General" area, someone who may read everything, the role decided
only on the server, searching all allowed documents at once, splitting by headings, one chunk per table row.
**Not taken:** login without a password, rules written in code, hiding personal data by role (whoever may open the file
can read it anyway), a fixed relevance threshold.

## 4. Access

- A **department** is a set of people. The **folder** stays the only unit of access. A folder is `company` (everyone),
  `restricted` (granted departments and people) or `private` (one person).
- Grants only add. There are no "deny" rules, so "why can she see this?" always has a simple answer.
- "Reads all folders" is a flag on a person (the reference repo's executive role). It never includes private folders.
- **Private folders:** any member can create them and upload. Admins see only the number and size. When a person leaves
  they are hidden at once and deleted after 30 days (configurable).
- **Restricted folders and admins:** admins manage them, but reading one needs a self-grant that is logged and visible to
  the folder's members, so IT does not silently read HR files.
- **Upgrade:** existing folders stay open to the company, new folders start restricted, and a banner asks the admin to
  review the open ones.
- **Taking access away** works on the next message, stops an answer being written within about 15 seconds, and hides
  chats that used that folder. Giving access back shows them again.

Admin page, *Settings > Access*: People, Departments, Folders, **Check access** (pick a person, see every folder and the
reason), History. "Check access" uses the same function as the real decision, so it cannot disagree with it.

New tables `departments`, `department_members`, `folder_grants`; new columns `groups.visibility`, `groups.private_to`,
`memberships.reads_all`, `chats.used_group_ids`. The old name `folder_access` is not reused, because upgraded databases
may still hold old rows under it. Company consistency is enforced with foreign keys, not only in code.

"Search everything I can read" gets its own endpoints, so installed mobile apps keep working. The list of allowed folders
is calculated on the server for each message, never sent by the client, and an empty list finds nothing.

## 5. Reading and finding

- **Parsers** return blocks (heading, paragraph, table row, page) instead of plain text. New formats: DOCX, XLSX, CSV.
- **Methods:** `records` (one row per chunk plus a table summary), `sections` (inside headings, 600 characters, no
  overlap), `pages` (slides), `window` (600/200, for text without structure).
- **Heading path** ("Report > Q3 > Expenses") is embedded with each chunk and stored separately.
- **Keyword search beside vector search**, in its own collection per company, merged as today. No Qdrant upgrade needed.
- **Follow-up questions:** search uses only the last message today, so "And for managers?" searches for just those words.
  A small model rewrites it into a full question; both versions are searched, so a bad rewrite cannot lose results.
- **Document versions and validity:** "Replace with new version", a responsible person, a review date, and the version
  date beside each citation. Three reviewers proposed this independently: an answer from last year's policy is found
  correctly, cited correctly, and still wrong. No guardrail catches that.

## 6. The Autopilot (replaces the human who tunes chunking)

| Step | Who | What happens | When |
|---|---|---|---|
| 1. Inspect and choose | code | Picks the method from the file's real structure and writes the reason: "One chunk per row: 412 rows; sections would have cut 38" | every upload |
| 2. Self-check | code | No text lost, tables and sections whole, sizes sensible. If not, tries the next method | every upload |
| 3. Write an exam | **agent** (local model) | Writes questions with the exact sentence that answers them. Code discards any question whose quote is not word for word in the document | background |
| 4. Diagnose | code | For each failed question: text cut, not found, no room, or found but answered wrongly | background |
| 5. Repair and tune | code | Tries at most 5 recipes in memory, never on the live index. Broken documents first | background |
| 6. Judge answers | **agent** (local model) | Correct, complete, supported by the text? Advisory until calibrated per language | background |
| 7. Switch | code | Only with proof on questions not used for tuning. The new index is complete before the switch; one click goes back | background |

Each document shows one of four results with its evidence: **chosen by rule**, **measured gain**, **no difference
proven**, **not enough evidence**.

- Questions are pooled by file format across the company; a folder or a large document gets its own numbers only with
  about 100 valid questions of its own. A gain is claimed from about 150 questions.
- Question texts inherit the folder's access and are deleted with the document. Private folders are never pooled.
- Choosing among five recipes needs no language model: trying all five is cheaper and repeatable. That is why there is no
  "parameter agent".

**How you can check that it works**

1. *Your questions:* it is scored on real questions it never saw, against today's app.
2. *Sabotage:* started on a deliberately bad setting, it must recover by itself.
3. *Placebo:* given two identical settings, it must answer "no difference proven".
4. *You against the agent:* tune the same files by hand; it should match or beat you.

Expect "no difference proven" often. On healthy documents that is the right answer, because the rules already did the work.

## 7. Guardrails

Order for one message: access -> limits -> question check (while searching) -> flagged text marked and all excerpts
fenced as data -> answer released sentence by sentence -> support check marks sentences the documents do not back up.

- The access step always blocks on failure. Model-based checks that fail let the message through and log it.
- The support check **marks**, it never deletes: the candidate model scores 0.79 Arabic, 0.82 German, 0.87 English on a
  public test, too weak to censor.
- **Uploads:** text invisible to a reader is held back (a rule for any language, tried on real files first). Text that
  merely looks like an instruction is only marked until false alarms are below 1 in 1,000. One entry per document, never
  one per chunk.
- **Personal data:** the admin is warned at upload ("contains 34 IBANs and everyone can read this folder").

**NeMo Guardrails 0.25: feasible, not in version 1.** It installs cleanly beside our locked packages (tested), is Apache
2.0, and can use local models through an OpenAI-compatible address. But the engine most examples use is being removed (from
0.27 at the earliest), and the new one has no document checks, no fact checking and no custom actions, which we need most.
It also sends usage statistics unless switched off. It becomes one candidate behind our own interface and may be switched on
if it beats our rails on the same tests.

**Guard Lab (the agent that improves guardrails)**
- First: a fixed set of attacks **and honest questions** in Arabic, German and English, a runner, and a pass/fail gate. It
  runs on every change of model, prompt or guard setting.
- Then: an *attacker* agent that varies attacks in a sandbox with invented data, and a *proposer* agent that suggests
  settings. Neither sees a hidden part of the test. A person approves every change.
- It can never touch access rules, search filters, the test set or the gate. A guard that rewrites its own rules can also
  weaken them, and nobody could audit it.

## 8. Agents we build, and agents we refuse

| Build | Refuse, and why |
|---|---|
| Exam writer | Supervisor agent: the order of steps is fixed |
| Answer judge | Agent guessing chunk sizes: trying all five is cheaper and repeatable |
| Question rewriter | Agent cutting the text: slow, and structure already does it |
| Attacker and proposer (Guard Lab, second step) | Agents debating while the user waits |
| Page reader (exists, only for PDFs without heading signals) | Any language model in an access decision |

Background work gets its own `jobs` and `job_steps` tables: resumable, cancellable, one at a time per company, always
yielding to live chat. The current queue would run a long job twice, because it hands a task out again after 5 minutes.

## 9. Local models and installation

Candidates from public model pages. Fit and speed are **not measured**.

| Machine | Chat | Embedding | What runs |
|---|---|---|---|
| 16 GB, no GPU (demo) | qwen3.5:4b | qwen3-embedding:0.6b | Autopilot steps 1 and 2; scoring of questions people wrote |
| 12-24 GB GPU | qwen3.5:9b or gemma4:12b | qwen3-embedding:0.6b | everything, judge advisory |
| 48 GB or more | Qwen3.8-27B or gemma4:31b | qwen3-embedding:4b | everything |

- The default chat model `llama3.1:8b` does not officially support Arabic and should be replaced.
- **Develop with the local embedding model from now on.** Search results measured with Bedrock Titan do not carry over.
- `LOCAL_ONLY=true`: start is refused if any outside service is configured, the containers have no internet route, and an
  automatic test runs upload, chat and tuning with the network blocked.
- One install command (secrets, database, models), a first-run wizard, invitation links on screen (no mail server needed),
  billing hidden. `backup`, `restore` and `upgrade` commands with a tested restore.

## 10. Build order

Each slice is usable alone. The next one starts only when the gate is passed.

| Slice | Content | Gate |
|---|---|---|
| **0. Honest baseline** (M) | Fix the defects of section 11; scoring command with the 72 questions; local embedding model; trial of a bundled database | Scores repeatable; no old text after a re-index; trial stack signs in and uploads without internet |
| **1. Access** (L) | Departments, grants, private folders, access page, history, "search everything", excerpts fenced | **0 leaks** over every route x role x revoked access |
| **2. Reading** (L) | Blocks, DOCX/XLSX/CSV, methods, keyword search, follow-ups, "replace with new version", Autopilot steps 1-2 | Usable >= 0.85, reported per language; 0 answers from replaced versions |
| **3. Checkable answers** (L) | Citation opens the page, honest "not in your documents", support marks, sentence release, feedback, validity dates, Guard Lab set and gate | >= 95% of claims supported (100 answers checked by hand); <= 2% honest questions blocked; >= 90% of unanswerable questions refused |
| **4. Autopilot complete** (L) | Exam writer, diagnosis, repair, judge, job queue, evidence page | The four proofs of section 6 |
| **5. Local edition** (L) | Installer, wizard, `LOCAL_ONLY`, backup and upgrade | An outsider installs it in <= 10 steps; 0 outside connections; restore works |
| **6. Next** | Attacker and proposer agents, NeMo comparison, scanned PDFs, single sign-on, shared-drive sync | decided by need |

Version 1 is slices 0 to 5. No list of tests can promise perfect; these gates make "good enough to ship" measurable.

## 11. Defects found in today's code (slice 0)

1. **Old text survives a re-index.** Chunks are overwritten by number and leftovers are never deleted (`rag/ingest.py`).
   Harmless while chunking never changes; wrong answers as soon as it does.
2. `PATCH /chats/{id}` does not check folder access (`api/v1/chat.py`).
3. The "platform models only" policy is applied only when a folder is passed (`agents/registry.py`). Every path today passes
   one; "search everything" would not.
4. A blocked question is sent to the model with the next message, as an "earlier question" (`api/v1/chat.py`,
   `workflows/chat.py`).
5. The input filter blocks honest questions and works only in English (`guardrails/input.py`).
6. `docker-compose.prod.yml`: the CPU profile fails without `PLATFORM_GPU_MODEL`, and setting it makes the missing GPU server
   the default model. Several images use `latest`.
7. The queue's 5-minute lease is never renewed (`workers/outbox.py`), so a slow PDF can be processed twice.
8. A company member can create folders in their hidden personal workspace, outside company policy (`api/v1/groups.py`). Read
   from the code, not yet tried.

## 12. Decisions for the owner

| # | Question | Recommendation |
|---|---|---|
| 1 | Self-installed product first, or rented service first? | Self-installed; keep the billing code, hide it. **Decided:** self-installed with monthly billing, so billing stays visible |
| 2 | May admins read restricted folders such as HR? | Only with a logged self-grant that the folder's members can see. **Decided:** yes for now, but admins only set up and do not chat |
| 3 | Smallest machine you promise? | One 24 GB GPU until a smaller card passes the gates; CPU only as a demo. **Decided:** none yet, demo first |
| 4 | Can you supply about 100 real questions with their documents, in your real languages? | Yes, before slice 2. Without them "good" is measured on our own examples. **Decided:** test on the example repo and public documents |
| 5 | Private documents of someone who leaves? | Hidden at once, deleted after 30 days; check with HR or legal. **Decided:** later |

Decisions 1 and 2 change rules recorded in `CLAUDE.md` (no per-folder access, only admins upload, rented multi-company
service). `CLAUDE.md` is updated together with the slice that changes each rule.

## 13. How the committee voted

14 motions: 4 unanimous (NeMo only as a candidate, Guard Lab with human approval, existing folders stay open, separate job
tables), 10 passed with changes, none rejected. What changed during the debate:

- The product reviewer first wanted to drop the Autopilot, then accepted it for version 1 with proof before every change.
- Three reviewers showed that the first proof rule could almost never pass with 40 questions. It was replaced by pooled
  questions and "repair broken documents first".
- The guardrails reviewer withdrew the proposal to hold back every flagged passage: 100,000 chunks at a 1% false-alarm rate
  would hide 1,000 honest passages.
- The orchestration reviewer dropped the reranker and the judge as a gate.
- Open disagreement: "search everything" comes in slice 1 (four of five; orchestration wanted slice 2), limited to folders
  that use the company's default embedding model.

## 14. Not verified

- Speed and memory of any local model; the GPU deployment; a bundled Supabase; a keyword-only collection on Qdrant 1.12.4.
- Quality in Arabic and German, for PDFs, and of questions written by a small local model.
- The best detector for injected instructions. Llama Prompt Guard 2 was not evaluated on Arabic and has a restrictive
  licence; Qwen3Guard dropped from 91% to 34% on unseen attacks in one small study.

## 15. Sources

- [Adaptive Chunking, arXiv 2603.25333](https://arxiv.org/abs/2603.25333), [Agentic AutoRAG, arXiv 2610.08452](https://arxiv.org/abs/2610.08452), [Chroma: evaluating chunking](https://www.trychroma.com/research/evaluating-chunking)
- NeMo Guardrails: [0.25.0 release](https://github.com/NVIDIA-NeMo/Guardrails/releases/tag/v0.25.0), [engine support](https://docs.nvidia.com/nemo/guardrails/v0.25.0/reference/rail-engine-support.md), [telemetry](https://docs.nvidia.com/nemo/guardrails/v0.25.0/resources/telemetry.md)
- Guard models: [Llama Prompt Guard 2](https://huggingface.co/meta-llama/Llama-Prompt-Guard-2-86M), [robustness study, arXiv 2511.22047](https://arxiv.org/abs/2511.22047), [multilingual support-check model](https://huggingface.co/MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7)
- [Adaptive attacks against published defences, arXiv 2510.09023](https://arxiv.org/abs/2510.09023)
- Local models: [Qwen3.5-9B](https://huggingface.co/Qwen/Qwen3.5-9B), [Qwen3.8-27B](https://huggingface.co/Qwen/Qwen3.8-27B), [Gemma 4](https://huggingface.co/google/gemma-4-31B-it), [Llama 3.1 8B](https://huggingface.co/meta-llama/Llama-3.1-8B-Instruct)
