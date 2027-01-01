# Social Media Insights

Paste a link to one social media post, or upload a video you may use, and get an explanation in which every point leads back to the speech, on-screen text, frame or caption it came from.

The platform is detected from the link. In the web app, each user's own Gemini account writes the reports, through Google Antigravity. The command line uses Claude through Claude Code. Reports are in Indonesian or English.

## Set up

You need macOS, [uv](https://docs.astral.sh/uv/) and FFmpeg.

```bash
uv venv --python 3.13 .venv && uv pip install --python .venv/bin/python -r requirements.txt
```

The web app needs Google's [Antigravity CLI](https://antigravity.google), `agy`, on the computer that runs it. The command line needs [Claude Code](https://claude.com/claude-code) instead, signed in: run `claude` in a terminal and type `/login`. Neither needs an API key.

### Gemini accounts

After signing in to the app, each user connects their own Google account once, before the first analysis:

1. Select **Masuk dengan Google** (Sign in with Google), then open Google's sign-in page.
2. Sign in there. Antigravity's page then shows a code. Paste it into the app.
3. Choose a model. The list comes from Antigravity and holds only the models that account may use. The choice is remembered, and can be changed before every question.

- Under the model, the app shows every usage limit Antigravity reports for that account, such as 5-hour, daily or weekly, with what is left and when it is full again. Which limits exist depends on the plan. They are read again after each report.
- Every user has a separate Antigravity login, model list and choice on the server. Reports count toward that user's own Antigravity limits. Nobody can use another user's login.
- Logins are kept in `~/Library/Application Support/Social Media Insights/Antigravity`, one folder per user, until the user selects **Putuskan** (Disconnect) under **Akun** (Accounts). They are not encrypted against whoever runs the computer.
- The app runs the unmodified `agy` and does not read the login it stores. Google's terms allow running `agy` this way. They forbid using its login in other software, and sharing one account between users. They do not say whether a website may keep logins for its visitors, so check [the terms](https://antigravity.google/terms) before you host this for others.
- Under those terms Google staff may view what is sent, and users must be 18 or over.

### Login and history

The web app needs a Clerk application, for signing in, and two Cloudflare services for each user's history: a D1 database for the list, and a private R2 bucket for the files. It does not start without them.

1. Collect the values below, then run `.venv/bin/python setup_keys.py`, which asks for each one and saves it in `.env`. Git ignores `.env`; never share it.
2. In the [Clerk dashboard](https://dashboard.clerk.com), create an application and copy its **Publishable key**. The secret key is not needed. Use a development key (`pk_test_`), because the app runs on `localhost`.
3. In the Cloudflare dashboard, open **R2** and create a bucket. Leave public access off.
4. Under **Manage API tokens**, create a token with **Object Read & Write** for that bucket only. Copy the account ID, bucket name, access key ID and secret access key.
5. Open **D1 SQL database**, create a database and copy its **Database ID**. The app creates its tables when it starts.
6. Create a Cloudflare **API token** with one account permission: **D1: Edit**. It must belong to the same account as the bucket.

Anyone may create an account by default. To choose who can, change the restrictions in the Clerk dashboard.

The Cloudflare keys can read every user's history, and the D1 token can change every D1 database in that account. Anyone who can use this Mac account can read `.env`, so do not give copies of the app with your keys to other people. The command line has no login and saves nothing to the history.

### Labels

In **Riwayat** (History), select **Label** on an entry to choose from your labels or add a new one. An entry can have several. Select a label above the list to see only its entries.

Labels are for your own entries, and only you see them, also when you share an entry. A label disappears when no entry has it any more. Capital letters make no difference: "resep" and "Resep" are one label.

### Friends and sharing

1. Open **Teman** (Friends) and save a name. You then get a friend code to give to people you know.
2. Enter a friend's code to send a request. You are friends once they accept it.
3. In **Riwayat** (History), select **Bagikan** (Share) on an entry and choose friends. They find it under **Dibagikan ke saya** (Shared with me).

- A friend sees the video, the evidence and every question and answer of that entry, including ones added later. They cannot change or delete it.
- When a friend asks something else about it, or gets the post again, the result is saved as their own copy. You cannot take back that copy, or a report they downloaded.
- Access ends when you stop sharing, delete the entry, or either of you removes the other. An entry that is open at that moment stays readable until it is closed.
- People choose their own names, so check the code before you accept a request.
- Friends must use an app connected to the same Clerk application, D1 database and R2 bucket. The web app only answers on this Mac, so for now that means accounts that sign in on this Mac.

### Groups

Open **Grup** (Groups) to create a group, join one, or answer an invitation. You need a name under **Teman** (Friends) first.

| | Public (default) | Private |
| --- | --- | --- |
| Who can find it | Everyone with an account | Members and people who are invited |
| Who can join | Everyone, straight away, without approval | Only people who are invited |
| Who can invite | Every member | The author |

- To share, select **Bagikan** (Share) on an entry in **Riwayat** (History) and choose a group. Members see the same as a friend would, including answers added later, and a follow-up question makes their own copy.
- Invite people with their friend code, or pick a friend. They join when they accept.
- The author can rename the group, switch it between public and private, remove members, take entries out and delete the group. The author cannot leave it.
- Making a private group public lets everyone with an account see what was already shared in it. Making a public group private keeps its members.
- When someone leaves or is removed, what they shared leaves the group too. Someone removed from a public group can join again.
- Members see each other's names, not friend codes. An invitation shows who sent it.

## What you get

Without a question, in this order: what is in the content (every photo, or every part of the video), an explanation of it, a summary, and insights into what the content is really about. Each item has its key points, and diagrams, charts, code, prompts, tables and other useful text can be copied as Markdown or as text. Diagrams become Mermaid, charts become the table behind them, and values read from an axis are marked as estimates. With a question: a direct answer first, then what supports it. You can ask for the summary later too.

## Platforms

| Platform | From a link | Checked on 31 December 2026 with |
|---|---|---|
| YouTube | Videos and Shorts, with title and description | A real post: details and format choice |
| Instagram | Reels, videos and photos, with every photo of an album | Real posts: a photo read, video details and format choice |
| X | Posts with text, photos or video | A real text post, through to the report |
| Facebook | Public Reels and videos; many posts need a login | A real Reel: details and format choice. An older video was refused |
| LinkedIn | Posts with video or photos | Real posts: a photo read, video details and format choice. LinkedIn sometimes refuses; try again |
| TikTok | Videos and photo posts | A real post with 16 photos, through to the report |
| Threads | Recognized, but it shares no post content: paste the text or upload the video | The public embed, which holds no text |

### Accounts

Public posts need no account. When a post needs one, select **Masuk ke ...** (Sign in to ...) under the message, or open **Akun** (Accounts). A separate Firefox window opens on the platform's own sign-in page. Sign in there. The window closes by itself and the post is analyzed. YouTube uses your Google account. On other platforms you can choose "Continue with Google" if you signed up that way.

- You sign in once. The login lasts until the platform ends it or you select **Putuskan** (Disconnect).
- The app never sees your password and does not control the window. It only checks whether the login has arrived.
- Logins are stored in `~/Library/Application Support/Social Media Insights/Login`, a Firefox profile only your user account can read. Firefox does not encrypt login cookies, so anyone who can use your Mac account could copy them. **Hapus semua login** (Delete all logins) deletes the folder.
- Every post is tried without a login first. A login is used only when that fails.
- Disconnecting removes the login from this computer. To end the session at the platform too, use its own security settings.
- Platforms may limit accounts used by automated apps, so use this sparingly. Private posts are sent to the AI model like any other post.
- Threads cannot be read even with a login.
- Logins saved with **Masuk** belong to this Mac, not to one app user. Everyone who signs in to the app on this Mac can use them.

The window needs Firefox. Without it, or if you prefer, **Cara lain** (Another way) copies logins from Firefox, Chrome, Edge or Brave until the app stops. On the command line, add `--login app` for the saved logins or `--login firefox` for your own browser.

Tested with the real Firefox and a made-up platform, not with a real account.

Downloading a video from a live platform has not been tested, only from a local stand-in.

## Use

Web app. It opens in your browser at http://localhost:8600; press Ctrl+C in the terminal to stop it:

```bash
.venv/bin/python server.py
```

Command line:

```bash
.venv/bin/python cli.py "https://youtu.be/..." -q "Apakah harga termasuk parkir?"
.venv/bin/python cli.py --video clip.mp4 --text "caption" -o report.md
.venv/bin/python cli.py --video clip.mp4 --evidence-only   # no model is called
.venv/bin/python cli.py --delete-all
```

The first video with speech downloads the transcription model once (Whisper small, about 500 MB, from Hugging Face).

## What leaves your computer

| Sent to | What |
| --- | --- |
| The platform in the link | The request for the post, when you use a link |
| Google, through the user's Antigravity account (web app), or Anthropic, through Claude Code (command line) | Caption, creator name, public counts, transcript, text in the pictures, up to 20 frames and photos and your question |

| Clerk | Your sign-in details, when you sign in to the web app |
| Cloudflare R2 and D1 | From the web app: the video, its frames, the evidence, your questions and the answers, under your user ID; also your friend name and code, your friends, your groups, what you share, and your labels |

Transcription and text recognition run locally. What Google or Anthropic keeps follows the settings and terms of the account used.

Antigravity is an agent too, and has no switch that turns its tools off. The app denies commands, writing, browsing and the folders that hold keys and logins, stops a report as soon as the model opens anything but the post's own frames, and deletes the conversation from this computer afterwards.

Claude Code is normally an agent that can run commands. The app starts it with every tool, connected service, hook and personal setting turned off, in an empty folder, and saves no conversation. If any tool is still on, or an API key would be billed, the app stops the call.

On this computer, media and evidence are in `data/`, readable only by your macOS user. The web app deletes them about 10 minutes after its page is closed, or as soon as you sign out or the app stops. The copy in **Riwayat** (History) stays on Cloudflare until you delete it there or with **Hapus materi** (Delete material). Everything older than 24 hours is deleted the next time either interface is used.

**Before relying on links, check each platform's terms.** Several, including YouTube, restrict downloading. The app uses `yt-dlp` without imitating a browser, and with your login only when you choose it, so some links may be refused. Uploading a video you may use always works.

## Settings

| Environment variable | Default | Purpose |
| --- | --- | --- |
| `INSIGHTS_CLAUDE_MODEL` | `claude-opus-5-6` | Claude model, for the command line |
| `INSIGHTS_ANTIGRAVITY_DIR` | see above | Where users' Antigravity logins are kept |
| `INSIGHTS_WHISPER_MODEL` | `small` | `medium` is more accurate and slower |
| `INSIGHTS_DATA_DIR` | `data/` | Where material is kept |
| `INSIGHTS_PUBLIC_URL` | none | The https address of a hosted site |
| `INSIGHTS_BIND` | `127.0.0.1` | The address the server listens on |

## Host it for other people

`Dockerfile` and `compose.yaml` run the app on a Linux server behind a reverse proxy that handles HTTPS, such as Caddy. The container opens no port on the server.

On a hosted site, text recognition uses RapidOCR instead of Apple's Vision, signing in to platforms through Firefox is off, so only public posts and uploads work, and at most three posts or questions are worked on at once. Material is kept on the server for the times given above.

1. Copy the project to the server, without `data/`. Put `.env` beside `compose.yaml` and run `chown 10001 .env && chmod 600 .env`, so only the app's user can read it.
2. In Clerk, choose who may sign up. By default anyone can.
3. Start it, with the name of the proxy's Docker network:

```bash
INSIGHTS_PUBLIC_URL=https://insights.example.com PROXY_NETWORK=pg-net docker compose up -d --build
```

4. Point the proxy at `social-smarts:8600`.

Visitors connect their own Google accounts, so the site pays for no reports. Their logins are in the `accounts` volume: keep it private, and leave it out of shared backups.

## Test

```bash
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/python -m pytest                      # builds real clips, no model calls
RUN_LIVE=1 .venv/bin/python -m pytest -m live   # sends 4 small reports to Claude; uses your plan
```

The media tests use the macOS voice "Damayanti" (System Settings > Accessibility > Spoken Content).

## Interface

`server.py` is a small local server, reachable only from this computer. The page in `web/` is plain HTML, CSS and JavaScript with no build step. The only code it loads from other sites is Clerk's sign-in form and its bot protection. Clerk's form is in English. Text from posts and reports is always inserted as plain text. It follows the system's light or dark mode.

## Limits of this release

- Threads links and live videos are rejected with an explanation.
- Every photo in a post is read, up to 35. The model sees at most 20 images per question, spread over the post; the text in the others is still read. Of several videos, only the first is read. The report says how many were not.
- Photos in Facebook posts are not read, and photos cannot be uploaded yet. The music or speech of a photo post is not read either.
- Videos over 60 minutes are rejected.
- The citation check proves that a reference exists and that quoted words match. It does not prove that the evidence supports the claim, or that the post is true.
- Text recognition uses Apple's Vision framework, so it needs macOS.

Design: [workflow](docs/workflow.md) and [algorithms](docs/algorithms.md).
