# Setting up meetings (Google Meet and Zoom)

This guide lists the steps only you can do, because they need your Google and Zoom accounts. Everything else Horus does by itself. Allow about 30 minutes. Nothing here creates a meeting or sends an email; that happens only when Horus schedules a real meeting.

What you end up with: Horus can create a Google Meet or Zoom meeting, put it on the Horus calendar, and send the invitation (in Arabic by default) with a working link, then move or cancel it and see who accepted.

The path used first is a **one-time Google sign-in** as the Horus mailbox. It is recommended because Google Cloud organisations created since 3 May 2024 refuse to create service-account key files by default (the rule is called `iam.disableServiceAccountKeyCreation`; Google's documentation says it "is enforced by default" for organisations created on or after that date), and a new Google Workspace gets a new Cloud organisation. The service-account way is kept in Part G for an organisation that allows keys.

Page names below are those Google and Zoom show in December 2026. If a button has moved, search the console's search bar for the name in quotes.

## Part A. A Google Workspace user for Horus

1. Sign in at admin.google.com as a Workspace administrator.
2. Menu > **Directory** > **Users** > **Add new user**. Use the Horus mailbox (for example the address Horus sends email from). One user is enough; it needs a Google Workspace licence that includes Calendar and Meet.
3. Sign in once as that user at calendar.google.com to accept the terms.

## Part B. A Google Cloud project, signed in as the Workspace administrator

1. Open console.cloud.google.com signed in as your Workspace **administrator** (not a personal Gmail account). The project must belong to your Workspace organisation, otherwise the "Internal" choice in Part C does not exist.
2. Top bar > project selector > **New project**. Name it `Horus`. Under **Organization** choose your own. On a brand-new Workspace the list may offer only "No organization": create the project anyway, because Google creates your organisation at that moment and links the project to it (Menu > **IAM & Admin** > **Manage resources** shows the project under your domain within a minute). Click **Create** and select the new project.
3. Open each link, check the project name at the top, and press **Enable**:
   - Google Calendar API: https://console.cloud.google.com/flows/enableapi?apiid=calendar-json.googleapis.com
   - Google Meet REST API: https://console.cloud.google.com/flows/enableapi?apiid=meet.googleapis.com

## Part C. The sign-in client ("Desktop app", audience "Internal")

1. Menu > **Google Auth platform** > **Branding**. If it says "Google Auth platform not configured yet", click **Get started**.
2. **App information**: app name `Horus`, support email: your own. **Next**.
3. **Audience**: choose **Internal**. (Internal means only users of your Workspace can sign in. It needs no Google review, and the permission Horus receives does not expire after seven days, which happens to "External" apps in testing.) **Next**.
4. **Contact information**: your email. **Next**. Tick **I agree to the Google API Services: User Data Policy**, then **Continue** and **Create**.
5. Menu > **Google Auth platform** > **Clients** > **Create client**.
6. **Application type**: **Desktop app**. Name: `Horus`. Tick **Use this client for an AI-powered agent** (Google's label for a client that an AI agent uses to act for a user; it gives no extra access). Click **Create**.
7. In the window that appears, click **Download JSON**. The file is named like `client_secret_....json` and lands in Downloads. (If the window was closed, click the client's name in the list and use the download icon.)

You do not need to add scopes anywhere in the console for an Internal app.

## Part D. Connect Horus (this is where the browser opens)

1. Open the Terminal panel in Claude and type: `~/Horus/configure-calendar`
2. Type the Horus mailbox address when asked.
3. When asked for the client file, press Enter if the command names the file you just downloaded. Otherwise drag the downloaded `client_secret_....json` into the Terminal window and press Enter.
4. Your browser opens on Google's page. **Sign in as the Horus mailbox** (not as yourself). Google may say the app is unverified or ask for confirmation: this is your own internal app, continue. **Tick every box** (calendar events, free/busy, Meet settings) and press **Continue**. The page then says "Sign-in received". You do not copy or paste any code.
5. Horus stores the permission in `~/.horus/google-oauth.json`, readable only by you, and refreshes it by itself.
6. Delete the downloaded `client_secret_....json` from Downloads when the command says it is stored.

If the browser shows "Error 403: org_internal", you signed in with an account outside the Workspace: run the command again and choose the Horus mailbox. "Access blocked" usually means the client type is not "Desktop app".

## Part E. Check

`~/Horus/configure-calendar` ends with a check. You can run it again at any time; it says which way Google is connected (sign-in or service account), what is missing, and tests a read-only call. Horus uses the sign-in when `~/.horus/google-oauth.json` exists, otherwise the service-account key.

What Horus can and cannot do with the Meet room: it sets the room to open access so invited guests and the meeting assistant enter without asking. Google's Meet API does not let an application admit people automatically beyond that, and adding an assistant account as co-host works only if that account is a signed-in Workspace user (set `HORUS_MEET_BOT_ACCOUNT`); otherwise `check` and the meeting result say so plainly.

## Part F. Settings written by the command (names only)

`HORUS_GOOGLE_USER`, `HORUS_GOOGLE_OAUTH_CLIENT_FILE` (default `~/.horus/google-oauth-client.json`), `HORUS_GOOGLE_OAUTH_TOKEN_FILE` (default `~/.horus/google-oauth.json`), `HORUS_GOOGLE_SA_FILE` (default `~/.horus/google-service-account.json`), `ZOOM_ACCOUNT_ID`, `ZOOM_CLIENT_ID`, `ZOOM_CLIENT_SECRET`, `ZOOM_USER`, optional `HORUS_MEET_ACCESS_TYPE` (OPEN, TRUSTED or RESTRICTED) and `HORUS_MEET_BOT_ACCOUNT`.

## Part G. Alternative: a service-account key (only if your organisation allows keys)

Use this only if Part C is not possible. If Google refuses to create the key with a message about the policy `iam.disableServiceAccountKeyCreation`, an organisation-policy administrator must change that rule for the project; the sign-in in Parts C and D avoids the problem.

1. In the Cloud console: **IAM & Admin** > **Service Accounts** > **Create service account**. Name `horus-calendar`. No roles are needed. **Done**.
2. Click the service account > **Keys** > **Add key** > **Create new key** > **JSON** > **Create**. The file downloads.
3. On the same page open **Details** and copy the **Unique ID** (a long number, the "client ID").
4. admin.google.com > **Security** > **Access and data control** > **API controls** > **Manage Domain Wide Delegation** > **Add new**. Paste the client ID. Scopes, one line, separated by commas:
   `https://www.googleapis.com/auth/calendar.events,https://www.googleapis.com/auth/calendar.freebusy,https://www.googleapis.com/auth/meetings.space.settings`
   Click **Authorize**. It can take a few minutes, rarely up to 24 hours.
5. Run `~/Horus/configure-calendar`, press Enter at the client-file question, and give the path of the key file when asked.

## Part H. Zoom (optional; only for meetings on Zoom)

1. A Zoom Pro (or higher) account for the host. Waiting-room-free joining and joining before the host need a licensed host.
2. Open marketplace.zoom.us signed in as a Zoom account owner or admin. Click **Developers** (lower left) to open the Created Apps page, click the plus sign next to **Developer** (upper left) and choose **Build an app**.
3. Choose **Server-to-Server OAuth App** and click **Create**. Name it `Horus`.
4. **App Credentials** shows the **Account ID**, **Client ID** and **Client Secret**. Keep the page open.
5. **Information**: a short description, your company name, your name and email. These are required to activate.
6. **Scopes** > **Add Scopes**. Add: `meeting:write:meeting:admin`, `meeting:update:meeting:admin`, `meeting:delete:meeting:admin`, `meeting:read:meeting:admin`. (Zoom may show them under **Meeting**. If your Zoom shows the older names, add the matching "Create, edit, delete and read meetings" scopes.) Also add `user:read:user:admin` if you want `check` to test the host user.
7. **Activation**: fix anything marked in red, then click **Activate your app**.
8. Run `~/Horus/configure-calendar` and, at the Zoom questions, paste the three values (the secret is hidden) and type the email of the Zoom user who will own the meetings.

Zoom does not email guests by itself when created through the API, so Horus sends the invitation as a Google Calendar event that carries the Zoom link; if Google is not connected it sends a standard calendar email from the Horus mailbox.

## If something goes wrong

Run `~/Horus/configure-calendar` again. Every message says what to do. The common ones:

- "Sign-in expired": Google ended the permission (password reset, administrator action, or it was unused for six months). Run the command again, type `again` at the sign-in question (Enter alone keeps the old sign-in) and sign in as the Horus mailbox.
- "API not enabled": open the link in the message and press Enable (Part B step 3).
- "Delegation" messages: only for the service-account way, Part G step 4.
- "Zoom app not activated" or a missing scope: Part H steps 6 and 7.
