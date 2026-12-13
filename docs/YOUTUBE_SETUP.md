# Connect POSTLY to YouTube

POSTLY uses Google's official YouTube Data API and desktop OAuth. You supply your own Google Cloud OAuth client; never send the downloaded JSON file or its contents to anyone.

## Create the Google Cloud project

1. Open [Google Cloud Console](https://console.cloud.google.com/) and create a dedicated project for your own personal uploads.
2. Check the current [YouTube API developer policies](https://developers.google.com/youtube/terms/developer-policies). Google's policy currently requires personal upload projects to have a project ID beginning with `mfk110-`. Use this project only for your own official YouTube channel and eligible non-child-directed client use. Do not distribute it as the credentials for a public POSTLY build.
3. Enable **YouTube Data API v3** for that project.
4. Configure the OAuth consent screen for your use. If it is in **External / Testing** mode, add your Google account as a test user. Google's OAuth documentation says refresh tokens issued to external testing apps can expire after seven days; a personal account may need to reconnect periodically. Keep the project in the appropriate user type and follow Google's current consent requirements.
5. Create an OAuth client with application type **Desktop app** and download its JSON file.

Official references: [OAuth for desktop apps](https://developers.google.com/identity/protocols/oauth2/native-app), [YouTube API authentication](https://developers.google.com/youtube/data/guides/authentication), and [enable an API](https://support.google.com/googleapi/answer/6158841).

## Connect in POSTLY

1. Start POSTLY and open **Connected Accounts**.
2. Read the terms and privacy links, then check the acknowledgement box.
3. Click **Choose OAuth file** and select the Desktop app JSON you downloaded. The file stays on your PC; POSTLY stores only its path in local settings.
4. Click **Connect / Reconnect YouTube**. Google sign-in opens in your browser. Sign in to the account that owns the channel and approve the requested upload and read-only permissions.
5. Return to POSTLY and select the channel to use. Category choices are loaded from YouTube for the configured region.

OAuth tokens are stored in Windows Credential Locker. Disconnecting removes the local saved token. POSTLY does not save tokens in SQLite or send your local video anywhere until you explicitly submit an upload.

## Prepare and publish a video

1. In **AI Assistant**, describe the YouTube upload, review the summary and metadata, and click **Confirm plan**.
2. Select that YouTube row and click **Review YouTube upload**.
3. In **Connected Accounts**, review the file, title, description, tags, category, visibility, and subscriber notification choice. Choose a visibility explicitly.
4. For a first test, choose **Unlisted** and use a small video you own. Click **Upload to YouTube** and confirm the dialog.
5. Keep POSTLY open while it uploads and checks YouTube processing. The video link appears only after YouTube returns an upload ID; POSTLY reports processing complete only after YouTube confirms it.

An upload can be accepted while processing is still underway. A link at that point does not mean processing has completed. YouTube decides whether an uploaded video is eligible to appear as a Short.

## Troubleshooting

- **OAuth JSON rejected:** download the JSON for an OAuth client whose type is **Desktop app**, not Web application.
- **No channel appears:** reconnect with the Google account that owns or manages the channel, then refresh channel details.
- **Permission or API disabled:** verify YouTube Data API v3 is enabled and the OAuth consent setup includes the signed-in account.
- **Quota exceeded:** YouTube Data API project quota is enforced by Google. Wait for quota reset or review the project quota in Cloud Console.
- **Sign-in expires:** reconnect. External apps in Testing mode can have short-lived refresh tokens.
- **Upload is processing:** leave the item as processing until YouTube reports completion; check again later in YouTube Studio.

POSTLY has not performed a real account sign-in or upload until you connect your own Google Cloud project. The local tests do not publish videos.
