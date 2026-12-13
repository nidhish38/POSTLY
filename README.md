# POSTLY

**Publish Smarter. Post Everywhere.**

POSTLY is a Windows desktop video publishing assistant. It includes a local video library, offline command assistant, official YouTube and Instagram publishing flows, persistent queue and history, dashboard, and local settings.

## Requirements

- Windows 10 or 11, 64-bit
- Python 3.12 or later (Python 3.13.7 was detected during setup)
- Internet access for the first-time dependency install

Dependencies are pinned in `pyproject.toml`. PyAV supplies FFmpeg libraries for local video details; a separate FFprobe install is not required. YouTube requires your own Google Cloud OAuth client. Instagram requires your own Meta app and a long-lived Instagram user token; POSTLY does not include or invent credentials.

## Set up and run

Open PowerShell in `C:\Coding\PROJECT\Postly`, then run:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
python -m postly.app
```

If PowerShell blocks virtual environment activation, you can run the installed app without activation:

```powershell
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m postly.app
```

The Video Library page lets you add folders one at a time, remove them from POSTLY, and scan them on demand. Scanning includes subfolders. You can select a folder to filter the list, select a video to preview it, and optionally turn on a two-minute folder monitor. Monitoring only discovers files; it never uploads anything. Removing a folder deletes only its registration and cached library records. POSTLY does not modify or delete the original videos.

The library recognizes common container extensions (MP4, MOV, M4V, MKV, WebM, AVI, WMV, and others). This is a local discovery list, not a guarantee that a platform will accept each file; platform-specific validation comes with publishing integrations. Preview playback depends on codecs available to Qt on Windows. If preview fails, the file remains in the library with a useful error message.

## Phase 3: Command Assistant

The **AI Assistant** page currently uses local rules only; it has no paid AI or internet dependency. You can name files, request all videos or the latest one to five videos, select a folder by name or scope, and use **Choose videos** for phrases such as "these two videos". It recognizes YouTube, Instagram/Reels, both platforms, quoted title/description/caption fields, hashtags, tags, and YouTube visibility. If a filename is ambiguous or the platform is missing, it asks for clarification and disables confirmation.

Every task appears in a review table. Select a row to see its thumbnail, use **Edit details** to change metadata, then **Confirm plan** to approve the request locally.

## Phase 4: YouTube

Open **Connected Accounts** and follow [docs/YOUTUBE_SETUP.md](docs/YOUTUBE_SETUP.md) to create and select your own Google Cloud Desktop OAuth client. POSTLY uses Google's official OAuth flow, stores access credentials in Windows Credential Locker, loads your channel and category list, and provides a resumable uploader with progress, retry handling, cancellation, and a YouTube processing check.

To publish an assistant task, confirm the plan, select its YouTube row, and click **Review YouTube upload**. Check the prepared details, choose Public, Private, or Unlisted, then click **Upload to YouTube** and confirm. Nothing publishes merely because a folder is scanned or a command is interpreted. No real sign-in or upload has been tested because it requires your own Google Cloud project and account.

## Phase 5: Instagram Reels

Open **Connected Accounts â†’ Instagram Reels** and follow [docs/INSTAGRAM_SETUP.md](docs/INSTAGRAM_SETUP.md). Meta's Instagram Login publishing API supports Business and Creator accounts, not personal accounts. Add Instagram API with Instagram Login to your own Meta Business app, enable `instagram_business_basic` and `instagram_business_content_publish`, and generate a long-lived user token in the App Dashboard. POSTLY verifies the account type and publish access, then stores the token in Windows Credential Locker. It never asks for your Instagram password or Meta app secret.

To publish, confirm an Instagram instruction in the assistant, choose **Review Instagram Reel**, enter the public HTTPS URL for the video, review the caption, then confirm **Publish Reel**. Instagram Login requires Meta to fetch the video from a public URL. POSTLY does not upload the local video to a hosting provider; use storage you control. POSTLY waits for Meta's `PUBLISHED` container status before reporting success.

## Phase 6: Publishing Queue and History

The **Upload Queue** and **Publishing History** pages show independent records for each platform. Queue rows refresh automatically and include progress, status messages, errors, platform IDs, and published links. YouTube transfers can pause and resume at upload chunk boundaries. Failed or interrupted jobs require an explicit review before retrying. If POSTLY restarts during an upload, it changes the job to **Needs review** and never retries automatically. Confirm the result in YouTube or Instagram before preparing another attempt. Repeated requests for the same file and account are blocked to reduce accidental duplicates. YouTube resumable session URLs are kept in Windows Credential Locker, not SQLite.

The local verification suite uses temporary SQLite files and local application behavior; it does not authenticate, contact either platform, or publish a video. Run it from the project directory in PowerShell:

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m compileall -q src tests
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

To check the UI, start POSTLY with `python -m postly.app` from the activated `.venv`, then open **Upload Queue** and **Publishing History** in the sidebar. They should show the empty state until you begin an explicitly confirmed platform upload. Close and reopen the app and confirm those pages still load. Real publishing checks require your own connected accounts and remain separate from the local test suite.

## Phase 7: Windows build and install

POSTLY builds as a PyInstaller one-folder application so its Qt, video, and Python runtime files remain together beside `POSTLY.exe`. From PowerShell in the project root, run:

```powershell
.\tools\build_windows.ps1
```

If PowerShell blocks scripts, use a process-only policy override (it does not change the machine's saved policy):

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\tools\build_windows.ps1
```

The completed app is `dist\POSTLY\POSTLY.exe`. Install it for the current Windows user, without administrator access, by running `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\tools\install.ps1`; this copies the bundled folder to `%LOCALAPPDATA%\Programs\POSTLY` and creates Desktop and Start menu shortcuts. To remove the application files and shortcuts, run `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\tools\uninstall.ps1` from the project folder. Uninstall keeps POSTLY's local database and Windows Credential Locker entries.

The project virtual environment needs the optional build dependency. The build script installs it when missing; an online first build may be required. Build output is Windows-specific and must be generated on Windows. Dashboard shows real library totals, publishing counts, recent confirmed posts, account connection state, and shortcuts. Settings saves theme, YouTube visibility, default folder, monitoring, and network retry preferences. Review-before-publish remains required. The app writes a rotating technical log at `%LOCALAPPDATA%\POSTLY\POSTLY\postly.log` (a 2 MB log and up to three 2 MB backups). It logs diagnostic errors, not credential values.

## Check Phase 4

1. Follow `docs/YOUTUBE_SETUP.md` to set up your own project and OAuth client. Do not put the JSON file in the repository.
2. Connect your channel and confirm its name and dynamically loaded video categories appear.
3. In the assistant, prepare and confirm a YouTube command, choose **Review YouTube upload**, and verify that the file and metadata are populated.
4. For a real first publish, select a small video you own, set visibility to **Unlisted**, and confirm the upload. Keep POSTLY open while it uploads and checks processing.
5. Disconnect and reconnect to verify credential removal and renewal behavior.

Local tests validate metadata, page setup, and integration wiring. They do not authenticate or publish.

## Check Phase 5

1. Follow `docs/INSTAGRAM_SETUP.md` to configure your own Meta Business app and generate a long-lived token for your Business or Creator account.
2. Open **Connected Accounts â†’ Instagram Reels**, accept the terms acknowledgement, paste the token, and click **Connect / Verify token**. Confirm the username, account type, and current publishing quota.
3. In the assistant, prepare an Instagram instruction, confirm the plan, select that Instagram row, and click **Review Instagram Reel**.
4. Enter an HTTPS URL that Meta can fetch without sign-in. Check the caption, confirm the publish dialog, and keep POSTLY open while it waits for Meta.
5. Confirm the Reel appears on Instagram and that POSTLY shows the Meta permalink or media ID. Disconnect and verify the token is removed from POSTLY.

Local tests do not contact Meta or publish. A real test requires your Meta app, access token, eligible account, and a video URL you control.

## Check Phase 3

1. Open **AI Assistant** and enter `Upload GTA.mp4 to YouTube` using a file in the scanned library.
2. Try `Upload GTA.mp4 to YouTube and Travel.mp4 to Instagram`.
3. Try `Upload [video] to both platforms as Unlisted title "My title" caption "My caption" #travel`.
4. Try a duplicate filename or leave out the platform; confirmation should stay disabled until clarified.
5. Use **Choose videos**, check exactly two files, enter `Upload these two videos to both platforms`, and review the resulting four tasks.
6. Edit a row and confirm the plan. Select a row and send it to the matching platform's review form.

## Check Phase 2

1. Add a folder containing a few video files and click **Scan folders**.
2. Check that file names, sizes, duration, resolution, format, and modified date appear.
3. Select a video and check the preview, thumbnail, and Play/Pause behavior.
4. Close and reopen POSTLY; check that registered folders and scan results remain.
5. Remove a folder from POSTLY and confirm that the original files remain in Explorer.
6. Optionally turn on **Monitor every 2 min**, copy a test video into that folder, and wait for the next scan. The monitor never queues or publishes files.

## Project structure

```text
Postly/
├── assets/
│   ├── postly.ico
│   └── postly_logo.png
├── docs/                         # Google and Meta configuration guides
├── src/postly/
│   ├── app.py
│   ├── assistant/                # Offline command parsing
│   ├── instagram/                # Official Meta publishing client
│   ├── library/                  # Scanning, SQLite models and repository
│   ├── publishing/               # Queue controls
│   ├── ui/                       # Dashboard, settings, library and publishing screens
│   └── youtube/                  # OAuth, resumable uploads and processing checks
├── tests/                        # Local test suite; no real platform uploads
├── tools/
│   ├── build_windows.ps1
│   ├── create_icon.py
│   ├── install.ps1
│   └── uninstall.ps1
├── POSTLY.spec                   # PyInstaller one-folder build
├── pyproject.toml
├── README.md
├── PRIVACY.md
└── TERMS.md

Generated Windows output:
dist/POSTLY/POSTLY.exe            # Keep its supporting folder beside the executable
```
## Architecture

Phase 3 files are `src/postly/assistant/models.py`, `src/postly/assistant/parser.py`, and `src/postly/ui/assistant_page.py`. Phase 4 adds the official Google API client and uploader; Phase 5 adds the Instagram Login API client and Reels publisher.

- `ui/`: PySide6 windows, pages, dialogs, and user feedback.
- `library/`: selected folders, local scan results, media metadata, and thumbnails. SQLite data is saved under the Windows local application data folder (`POSTLY/postly.sqlite3`); thumbnail cache is stored separately.
- `assistant/`: offline rule-based command parsing and review summaries.
- `youtube/`: YouTube OAuth, API client, upload validation, retries and processing checks.
- `instagram/`: Instagram user-token storage, Meta API client, Reel validation and publication checks.
- `ui/`: PySide6 windows, pages, dialogs, and worker jobs.

Original media files remain read-only to POSTLY. Credentials are never stored in SQLite.

## Current phase scope

The command assistant prepares local plans. YouTube publishes only after confirmation. For Instagram, POSTLY sends the confirmed public video URL and caption so Meta can fetch the media. The folder monitor only rescans the local library. Upload attempts are persisted in separate YouTube and Instagram queue records. The queue tracks progress, retries, errors, platform IDs, and confirmed links; History keeps completed and unresolved outcomes across restarts. If POSTLY closes during an upload, it marks the outcome for review and does not retry automatically. Check the destination platform before retrying to avoid duplicate posts. YouTube resumable session URLs are stored only in Windows Credential Locker.
