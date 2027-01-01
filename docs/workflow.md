# Social Media Insights: workflow

Status: release 1 is built (31 December 2026). See the [README](../README.md) to run it. Tested with real clips and real Claude answers. The platforms in release 3 were added the same day; the README lists what was checked for each.
Source: [the product idea](../ideas/Social-Media-Insights.md) and the TikTok prototype in `~/Documents/projects/titkok`.
Details of each step: [algorithms.md](algorithms.md).

## The design in one idea

The app has two operations, and they never mix.

| Operation | What it does | When it runs | Uses the network for |
| --- | --- | --- | --- |
| `prepare(link)` | Turns one post into an **evidence record** | Once per version of a post | The social platform; a transcription service, if you choose a hosted one |
| `ask(record, question, model)` | Turns the record into a **cited report** | Every question or model change | The chosen model provider |

`ask` cannot reach the social platform. That is what makes follow-up questions and model changes reuse the same material, and it makes the rule easy to test.

## Main workflow

```mermaid
flowchart TD
    A["User pastes a link and an optional question"] --> B["1. Resolve: which single post is this?"]
    B -->|"not a supported post link"| X["Explain and show an example link"]
    B --> C{"Saved record for this user, post still unchanged?"}
    C -->|"yes"| G
    C -->|"no"| D["2. Fetch: get the media and caption"]
    D -->|"nothing usable"| Y["Stop. Offer upload or pasted text. No model call"]
    D --> E["3. Extract: speech, on-screen text, frames"]
    E --> F["4. Record: number the evidence, list the gaps"]
    F --> G["5. Ask: send question and evidence to one model"]
    G --> H["6. Verify: check every citation"]
    H -->|"first failure"| R["Ask the model once to correct it"]
    R --> H
    H -->|"passed, or invalid claims removed"| I["7. Show: answer, evidence, coverage"]
    I -->|"new question or another model"| G
```

| Step | Input | Output | Rule that must hold |
| --- | --- | --- | --- |
| 1. Resolve | Pasted link | Platform, post ID, clean URL | Only allowed hosts, checked at every redirect |
| 2. Fetch | Clean URL | Media files, caption, metadata | A login page or thumbnail never counts as the post |
| 3. Extract | Media files | Speech, text and frames, all with times | One extractor failing does not stop the others |
| 4. Record | Extracted items | Read-only evidence record | Missing is recorded as missing, never as zero or empty |
| 5. Ask | Record, question, model | Draft report | The model has no tools and sees only this post |
| 6. Verify | Draft report, record | Checked report | No factual claim is shown without a valid reference |
| 7. Show | Checked report, record | Screen, Markdown or JSON | Coverage comes from the record, not from the model |

## What the user sees

| Progress message | Steps | If it goes wrong |
| --- | --- | --- |
| Checking the link | 1 | Says what kind of link it was and shows the kind needed |
| Getting the post | 2 | Says what was reachable; offers upload or pasted text |
| Reading speech, text and images | 3 and 4 | Continues with what worked and lists what is missing |
| Writing the answer with *model name* | 5 and 6 | Keeps the record; offers retry or another model |

Without a question, the report uses this order:

1. **What is in the content**: one entry for every photo sent to the model, or for each part of a video, with its key points and the diagrams, charts, code, prompts, tables or text worth copying
2. **Explanation** of what was identified, in plain paragraphs
3. **Summary**
4. **Insights**, labelled as interpretation
5. **What to do next**
6. **Conflicts and unanswered questions**
7. **Coverage**: what was available, partial or missing

Copyable text whose words are mostly missing from the text the computer read is removed. If a photo sent to the model has no entry, the model is asked once to correct the report.

With a question, the **answer** comes first, followed by what the post says and shows, and then parts 4 to 7.

Selecting a reference opens the moment in the video, the slide, the page or the caption passage.

## Job states

A job is always in exactly one state. The web app and the CLI show the same states.

```mermaid
stateDiagram-v2
    [*] --> resolving
    resolving --> fetching
    resolving --> ready: saved record reused
    resolving --> rejected: unsupported link
    fetching --> extracting
    fetching --> blocked: nothing usable
    blocked --> extracting: user uploads media or text
    extracting --> ready
    extracting --> blocked: no usable evidence
    ready --> answering: ask
    answering --> ready: report shown
    answering --> ready: model failed, record kept
    ready --> expired: deleted or timed out
    rejected --> [*]
    expired --> [*]
```

`ready` means the evidence record exists. A model failure returns to `ready`, so a retry never downloads the post again.

## When something is missing

| Situation | Decision |
| --- | --- |
| Private, deleted or blocked post | State `blocked`. Zero model calls. Offer upload or pasted text. |
| Caption only | Continue, labelled "caption-only report". Speech and visual questions stay unanswered. |
| Speech could not be transcribed | Continue. Coverage says `failed`, which is different from a silent clip (`absent`). |
| Part of a long video failed | Continue. Coverage lists the missing time range. |
| Caption and speech disagree | Show both with references. Do not pick a winner unless other evidence settles it. |
| Model fails or hits a limit | Return to `ready`. The user chooses retry or another model; the app never switches on its own. |

## Code structure

Both interfaces call the same two functions, so they cannot drift apart.

```text
server.py               Local web server only
web/                    The page: HTML, CSS and JavaScript
cli.py                  Command line only
insights/
  workflow.py           prepare(), prepare_upload() and ask(); the only place steps are ordered
  resolve.py            Step 1
  platforms.py          Step 1: hosts and link patterns, one entry per platform
  window.py             Opt-in: the sign-in window and its saved logins
  login.py              Reads one platform's login from a browser profile
  sources/download.py   Step 2: one shared reader for every platform
  sources/upload.py     Step 2; user-supplied video or text
  extract/all.py        Step 3; runs the extractors and records coverage
  extract/media.py      Step 3; safe FFmpeg calls
  extract/frames.py     Step 3
  extract/ocr.py        Step 3
  extract/speech.py     Step 3
  record.py             Step 4; the evidence record and its format
  models/base.py        Step 5; report format, prompt and common model interface
  models/claude_code.py Step 5; one file per provider
  blocks.py             Diagrams, charts, tables and code as Markdown and text
  verify.py             Step 6
  render.py             Step 7; Markdown and JSON
  text.py               Every sentence shown, in Indonesian and English
  store.py              Saving, reuse and deletion on this computer
  settings.py           Reads the Clerk and Cloudflare keys from .env
  account.py            Checks the login token Clerk issues
  history.py            Each user's finished analyses: list in D1, files in R2
  friends.py            Friend requests, and who may open a shared history entry
  groups.py             Groups, their members and invitations, and who may open what is shared in them
  labels.py             A user's labels on their own history entries
  database.py           Sends SQL to Cloudflare D1
```

To add a platform, add one entry in `platforms.py` and choose its reader in `workflow.py`. Most use the shared reader unchanged. To add a model, add one file in `models/`. Nothing else should need to change; if it does, the boundary is wrong.

## What changed from the prototype

The prototype itself is untouched. "Today" refers to its code.

| Today | Problem | Change |
| --- | --- | --- |
| `analyzer.py:84` runs the agent with `--dangerously-skip-permissions` | Text inside a post could make the agent run commands or read other files | Run Claude Code with every tool turned off, and stop if any is still on |
| `analyzer.py:31-33` asks about audio, but only metadata and the storyboard are supplied | The model has to guess what was said | Add a timed transcript as evidence |
| `downloader.py:32` takes six frames and returns only file paths | For a 24-second clip the frames fall at 1.2 s, 5.5 s, 9.8 s and so on, so short text is missed, and nothing can be cited by time | Sample more densely and keep the time of every frame |
| `downloader.py:72` shrinks every frame to 360 pixels high | Small on-screen text becomes hard to read | Run OCR on full-size frames |
| `downloader.py:30` returns 10 seconds when the duration check fails | An invented duration produces wrong timestamps | Return unknown and record the gap |
| `downloader.py:158-160` turns missing counts into 0 | Missing and zero look the same | Keep `null` |
| `downloader.py:12` accepts any path on TikTok | Profile links pass validation | Accept only single-post links |
| `app.py:104` and `cli.py:47` always call the downloader | Each question repeats the download step and all extraction | Reuse the evidence record |

The FFmpeg calls, optional question and Markdown export are kept. Streamlit is replaced by a custom page.

## Build order

| Release | Build | Done when |
| --- | --- | --- |
| **1. Prove the answer** | TikTok video, one vision-capable model, all seven steps, video or text upload as the fallback | The seven acceptance checks below pass |
| **2. Prove reuse** | Other models, model switching, photo and carousel uploads | Switching models makes zero platform and transcription requests |
| **3. Add platforms** | Instagram and YouTube, then X, Threads, Facebook and LinkedIn, one format at a time | Each format passes with authorized test posts before it is advertised |

Within release 1, build in this order: evidence record, model call without tools, verification, speech, frames and OCR, then the interface. This removes the unsafe agent early and gives every later part a format to fill.

### Acceptance checks and where they are met

| Check from the product idea | Met by |
| --- | --- |
| Share link alone gives a report with references | Steps 1 to 7 |
| Speech-only detail is cited; without audio it is unanswerable | Timed speech evidence; coverage; verification |
| Silent clip with text is answered from the right frame | OCR evidence with frame times |
| Caption contradicting speech gives two cited observations | `conflicts` in the report, which needs two references |
| Blocked link gives a next step and zero analysis calls | State `blocked` comes before `ask` |
| Follow-up reuses evidence; export keeps link, coverage and references | `ask` takes a record; `render.py` reads the record |
| Instructions in a post cannot run commands or read files | Model has no tools; evidence is passed as data |

## Decisions

| Decision | Release 1 | Still open |
| --- | --- | --- |
| Model | Web app: Gemini and the other models each user's own Antigravity account offers, through `agy`, chosen by the user. Command line: Claude, `claude-opus-5-6`, through Claude Code with all tools off. No API key. If a chosen model is no longer offered, the first one on the list is used. | GPT |
| Transcription | Local, Whisper small | A larger model if Indonesian accuracy is not good enough |
| Keeping media | Until about 10 minutes after the page closes or the app stops, at most 24 hours | |
| Report language | Indonesian, with English as an option | |
| Platform access | `yt-dlp` without imitating a browser; a login only when the user signs in; upload as the fallback | Check each platform's terms before relying on links |
