# Connect POSTLY to Instagram Reels

POSTLY uses the official Instagram API with Instagram Login. It supports Instagram **Business** and **Creator** accounts. Personal accounts cannot publish through this API. This login path does not require a linked Facebook Page.

## Create and configure your Meta app

1. In [Meta for Developers](https://developers.facebook.com/apps/), create a **Business** app.
2. Add **Instagram** and choose **API setup with Instagram Login**.
3. In Business Login settings, add the Instagram account you manage as an app tester/developer or eligible app user, as needed for your app's access level.
4. Enable the `instagram_business_basic` and `instagram_business_content_publish` permissions.
5. For your own account or one you manage and have added to the app, **Standard Access** is the relevant access level. **Advanced Access** and Meta App Review are required if you want to serve professional accounts you do not own/manage. Business apps serving other people's business data may also need Meta business verification / Tech Provider access.
6. In the Instagram API setup panel, use **Generate token** beside your own Business or Creator account. Meta says Dashboard-generated tokens are long-lived (up to 60 days). Do not use your Instagram password.

Official references: [Instagram API with Instagram Login](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login), [Business Login and token lifecycle](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/business-login), [Get started and account types](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/get-started), and [access-level requirements](https://developers.facebook.com/documentation/instagram-platform/content-publishing).

## Connect in POSTLY

1. Open **Connected Accounts → Instagram Reels**.
2. Accept the account and platform terms acknowledgement.
3. In Meta App Dashboard, generate a long-lived token for your account and paste it into POSTLY's masked token field.
4. Click **Connect / Verify token**. POSTLY checks the profile's account type and the content publishing limit endpoint. It stores the token in Windows Credential Locker only; disconnecting removes it.

POSTLY never asks for your Instagram password or Meta app secret. The Meta Dashboard token flow avoids embedding an app secret in a Windows desktop binary. POSTLY can refresh a saved token after Meta's minimum token-age requirement; a token that is allowed to expire must be generated again in Meta App Dashboard.

## Publish a Reel

Instagram Login publishing requires Meta to fetch the video from a publicly reachable HTTPS URL. POSTLY does **not** upload your local video file to a hosting provider. Put the video on storage you control using your own process, then enter that video's HTTPS URL in POSTLY. The URL must be fetchable by Meta without an interactive login. POSTLY sends the URL and caption to Meta; Meta fetches the video.

In the assistant, review and confirm an Instagram instruction, select its row, and choose **Review Instagram Reel**. Enter the public HTTPS video URL, review the caption, then click **Publish Reel** and confirm. POSTLY checks the container status, asks Meta to publish, and waits for Meta's `PUBLISHED` confirmation before showing a permalink or media ID.

Current Meta Reel specification highlights: MP4 or MOV; H.264 or HEVC video; 3 seconds to 15 minutes; maximum 300 MB; maximum width 1,920 pixels; 23–60 FPS; aspect ratio from 0.01:1 to 10:1 (Meta recommends 9:16). The API can still reject a file based on other characteristics or account eligibility.

The Instagram Login standard publishing flow uses `video_url` and a publicly reachable URL. Meta's resumable local-file upload flow is documented for apps using Facebook Login for Business; POSTLY uses Instagram Login so it does not send a local video file to Meta's upload endpoint.

Official references: [Content Publishing and Reels](https://developers.facebook.com/documentation/instagram-platform/content-publishing) and [Reel media specifications](https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/media).

## Troubleshooting

- **Personal account not eligible:** switch to a Business or Creator account in Instagram settings, then generate a fresh token.
- **Permission denied:** confirm both `instagram_business_basic` and `instagram_business_content_publish` are enabled and the token was generated from that app.
- **Account not available to the app:** add it under the app's Instagram API setup/testers for Standard Access, or finish the needed Advanced Access review for other people's accounts.
- **Media URL rejected:** confirm it uses HTTPS, is publicly fetchable by Meta, and serves the video bytes without a login page or expiring redirect.
- **Processing failed:** verify the MP4/MOV, codec, duration, size, and frame rate against the listed constraints.
- **Token expired or revoked:** generate a new long-lived token in Meta App Dashboard and reconnect.

Local tests do not contact Meta or publish media. Use only an account and app you are authorized to manage for your real test.
