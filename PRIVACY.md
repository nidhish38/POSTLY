# POSTLY Privacy Notice

**Last updated: December 13, 2026**

POSTLY runs on your Windows PC. It stores registered folder paths, discovered video metadata, application settings, and publishing drafts in a local SQLite database. Generated thumbnail images are stored in the local application cache. Original video files are not modified.

POSTLY keeps a rotating diagnostic log in its local application data folder (`postly.log`, up to three 2 MB backups). It can include local video filenames and sanitized error details to help troubleshoot failures. It does not intentionally log OAuth tokens, Instagram access tokens, YouTube resumable session URLs, or OAuth client file contents. The log stays on your PC unless you choose to share it.

For YouTube features, POSTLY uses the official YouTube Data API and Google OAuth. OAuth access and refresh tokens are kept in Windows Credential Locker; they are not stored in the SQLite database or written to POSTLY logs. POSTLY stores the path to the OAuth Desktop client JSON you select, not a copy of its contents. Keep that Google Cloud file private.

For Instagram features, POSTLY uses Meta's official Instagram Login API. The long-lived Instagram user token is kept in Windows Credential Locker and is never stored in SQLite or POSTLY logs. POSTLY does not ask for your Instagram password or Meta app secret. To publish a Reel with Instagram Login, POSTLY sends the public HTTPS video URL and caption to Meta; Meta fetches the video from the URL. POSTLY does not upload the original video to a hosting provider.

When you explicitly upload a video, the selected video and the metadata displayed in POSTLY are sent to Google/YouTube over HTTPS. POSTLY does not upload video files to any other hosting provider. Google processes that content under the [Google Privacy Policy](https://policies.google.com/privacy) and the [YouTube Terms of Service](https://www.youtube.com/t/terms).

Disconnecting YouTube removes POSTLY's saved OAuth token from Windows Credential Locker. You may also revoke the app from your Google Account's third-party connections page. Removing a registered folder removes its library records but leaves the original files untouched.

Disconnecting Instagram removes POSTLY's saved user token from Windows Credential Locker. You can also revoke the app in Instagram/Meta settings. URLs and captions are sent to Meta only after you confirm a Reel publish.

POSTLY does not send the local library or command text to an AI provider. Command interpretation is performed on this PC.
