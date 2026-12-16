# Getting started with Horus: a plain-language guide for the operator

This guide takes you from a fresh Mac to a running engagement, and then shows how to steer it. It assumes no technical background. Each command is a single line in a grey box with a Run button; pressing Run types it into the Terminal panel at the bottom of the Claude app. If a command asks you questions, click into the Terminal panel and type your answers.

Version 2, 13 December 2026.

## What Horus does now

- **Arabic first.** Everything that reaches people is in Arabic: formal Modern Standard Arabic in writing, educated Egyptian Arabic in meetings. An engagement runs in English only when the requester chooses English on the website, or when you switch it (Part C). Horus's own working records stay in English.
- **It writes and sends its own email.** Horus has its own mailbox on horushq.ai. Under the default autonomy profile it sends emails to the client, to stakeholders and to the decision maker without waiting for you. Every outbound email carries a blind copy to you, so you see what went out. Each email is written like a person wrote it and carries a short PDF note.
- **It leads its own meetings.** Horus creates the Google Meet or Zoom meeting, sends the invitations, joins by voice, leads interviews, presents decks by sharing its screen, and writes up the result. A meeting always starts with Horus saying that it is an AI agent and asking for consent.
- **It delivers in three to four weeks.** Plans are built around what the client must provide (documents, decisions, meetings). Everything else runs in parallel, and Horus never sits idle while it waits.
- **The autopilot keeps it moving.** A small background job wakes Horus when a reply arrives, when a meeting is due, at a time Horus set itself, or when work remains. Nobody has to open a session.
- **Decks and documents are rendered by Horus itself** as PDFs in the Horus brand, with exhibits on every body page, in Arabic right to left. Every deck also comes as a page Horus can present live.
- **You stay in control.** You can pause an engagement at any time, switch it to the supervised profile so nothing leaves without your yes, and read what Horus did in the blind copies and the log. Horus recommends; the client decides.

A few words you will meet:

- **The Claude app**: the application you are reading this in. Horus lives inside it as a plugin.
- **The Terminal panel**: a plain text window inside the Claude app where commands run.
- **API key**: a long password-like code that lets Horus use a service on your behalf. Treat keys like passwords. Never paste one into a chat. Keys go only into the `~/Horus/configure…` commands described below, which hide what you type.
- **The tunnel**: during a meeting the voice service has to be reachable from the internet. The tunnel (a free tool called ngrok) opens that door safely.
- **An engagement folder**: one folder per client project under `Horus/engagements` in your home folder. Horus keeps everything about that project there.
- **`~/Horus/…` commands**: every Horus command starts with `~/Horus/`. They work from any session and any folder.

---

## Part A. One-time set-up (about three hours, mostly waiting for accounts)

The order matters. Do the steps in sequence. Keep a notes app or password manager open for the values you collect, and delete them when the step is done.

### Step 1. Prepare the Mac

Run this once now, because version 2 adds commands. It builds Horus, runs its self-checks and creates the `~/Horus` commands. Run it again after any update of Horus, or if you move the project folder.

```bash
sh ~/Desktop/"Project Horus"/tools/setup.sh
```

### Step 2. Google Workspace for the Horus mailbox

Horus needs its own address. Never use your personal one.

1. Go to workspace.google.com and sign up for **Business Starter** with the domain horushq.ai. It is enough: it includes Gmail, Calendar and Meet. Create the first administrator account when asked.
2. Google asks you to prove that you own horushq.ai by adding a record (a TXT record) at the domain's DNS. The DNS is at Cloudflare: dash.cloudflare.com, then horushq.ai, then **DNS**, then **Records**, then **Add record**. Add what Google shows. If Google's set-up wizard offers to change the mail records (MX), skip that part. Step 3 does it in the right order.
3. In the Admin console (admin.google.com) open **Directory**, then **Users**, then **Add new user**. Create one user for Horus. We suggest horus@horushq.ai, with the name Horus.
4. Open that user, then **User information**, then **Alternate email addresses**, and add two aliases: hello and intake. They become hello@horushq.ai and intake@horushq.ai. Since 15 December 2026 the website shows the mailbox's own address, horus@horushq.ai, as the contact. Aliases deliver mail only after step 3.
5. Sign in to mail.google.com as the Horus user. Click the gear, **See all settings**, **Accounts**, then **Send mail as**, **Add another email address**, and enter the name Horus and hello@horushq.ai. Keep "Treat as an alias" ticked. If Gmail sends a confirmation code, it reaches this same mailbox once step 3 is done; come back and enter it. Then Horus can write from hello@horushq.ai.

### Step 3. Move the domain's mail to Google

This is where order matters. Cloudflare Email Routing owns the domain's current mail records. Google's records cannot go in until it is switched off. Do these in this order.

1. **Switch off Cloudflare Email Routing.** In dash.cloudflare.com open horushq.ai, then **Email**, then **Email Routing**, then **Settings**, and choose **Disable Email Routing**. Cloudflare removes the mail records it manages. If any old MX records that end in mx.cloudflare.net remain under **DNS**, **Records**, delete them.
2. **Add Google's MX record.** Under **DNS**, **Records**, **Add record**: type MX, name `@`, mail server `smtp.google.com`, priority `1`.
3. **Replace the SPF record.** Find the existing TXT record that starts with `v=spf1` and edit it so the whole value is `v=spf1 include:_spf.google.com ~all`. There must be only one SPF record.
4. **Generate and publish DKIM.** In the Admin console open **Apps**, **Google Workspace**, **Gmail**, **Authenticate email**, choose horushq.ai and click **Generate New Record** (2048 bits, prefix google). Copy the host name (`google._domainkey`) and the value. Add them at Cloudflare as a TXT record. Wait a few minutes, go back to **Authenticate email** and click **Start authentication**. Google can need up to 48 hours to accept a new key, and if it says the record was not found, try again later.
5. **Add a DMARC record.** At Cloudflare add a TXT record named `_dmarc` with the value `v=DMARC1; p=none`. This only reports; it blocks nothing. Tighten it later, once mail has run cleanly for a few weeks.

You can ask Horus to make these DNS changes for you. In a session, say "Move the horushq.ai mail to Google; I have switched off Email Routing." Horus uses the Cloudflare token from Part F (it needs the DNS permissions listed there) and makes the changes. You still generate the DKIM key in the Admin console and give Horus the host name and value it shows, because only you can sign in there.

What happens to the rest:

- **The website keeps working.** Moving mail does not touch the site.
- **The website's own notification emails to you stop** after the move, because they relied on Email Routing. The intake watcher does not need them: it reads new requests directly from the site. You will see new engagements by the acknowledgement Horus sends and by the Mac notification.
- Later website deploys leave the mail records alone. They touch Email Routing only if you set `HORUS_SITE_EMAIL_ROUTING=on`, and refuse even then while the MX records are not Cloudflare's.

Test it: send a message from any other address to hello@horushq.ai and check that it arrives in the Horus mailbox.

### Step 4. The app password, then `~/Horus/configure`

Horus reads and sends mail with an app password. It is not the account password. It works only for mail, and you can cancel it at any time.

1. Open a private browser window and sign in to Google as the Horus user (not as yourself). At myaccount.google.com open **Security** and turn on **2-Step Verification**.
2. Open myaccount.google.com/apppasswords, type the name "Horus" and click **Create**. Copy the 16 letters. If the page says app passwords are not available, 2-Step Verification is not on yet for this user, or the administrator does not allow it (Admin console, **Security**, **Authentication**, **2-Step Verification**). Horus also needs IMAP switched on for the user; if the check below says IMAP is off, the administrator turns on "POP and IMAP access" in the Gmail settings.
3. Press Run, then click into the Terminal panel. The command asks five things: the Horus mailbox address (it refuses a personal address), the app password (hidden; the spaces do not matter), the address people see and reply to (Enter for hello@horushq.ai), the sender name (Enter for Horus) and your own address, which receives the blind copy of everything Horus sends. At the end it signs in to the mailbox to check it. It sends nothing.

```bash
~/Horus/configure
```

You can run it again at any time. Pressing Enter on a question keeps the current value. Until the mailbox is the Horus one, Horus sends nothing on its own: an email from a personal address waits in your queue for your approval.

### Step 5. Google Calendar and Meet

This lets Horus create meetings and send invitations itself. The full click-by-click guide, with the Google pages as they look in December 2026, is in `backend/src/horus_calendar/SETUP.md`. In short:

1. In the Google Cloud console (console.cloud.google.com), signed in as the Workspace administrator, create a project named Horus and enable the Google Calendar API and the Google Meet REST API.
2. Under **Google Auth platform** set the audience to **Internal** and create a client of type **Desktop app**. Download its JSON file.
3. Press Run and answer the questions. Drag the downloaded file into the Terminal panel when asked. Your browser opens: sign in as the Horus mailbox, tick every box and continue. Nothing is copied or pasted.

```bash
~/Horus/configure-calendar
```

The command ends with a check that only reads: it creates no meeting and emails nobody. Delete the downloaded JSON file from Downloads when it says the sign-in is stored.

### Step 6. The voice accounts, ngrok and `~/Horus/configure-voice`

Horus speaks and listens in meetings through four services. You create the accounts and collect the keys first.

**Recall.ai** (sends the meeting bot into the call)

1. Sign up at recall.ai. Your account lives in one region, and its key works only there. The region is the first part of the address of your dashboard (for example eu-central-1 in eu-central-1.recall.ai). If you can choose, choose eu-central-1 (Frankfurt), the closest to Egypt.
2. Add a payment method (Recall charges for the time its bot spends in meetings). In the dashboard open **API Keys**, create a key and copy it.

**Anthropic API** (the fast model that answers in the first second of a reply)

This is separate from your Claude subscription. At platform.claude.com open **Settings**, **Billing**, and add credit; a few dollars cover the early tests. Then open **Settings**, **API keys**, create a key named Horus and copy it (it starts with sk-ant-).

**ElevenLabs** (Horus's ears and voice)

1. Sign up at elevenlabs.io and choose a **paid plan, Starter or above, now**. The Arabic voices come from the Voice Library, and the free plan cannot use Voice Library voices: with the free plan the Arabic voice fails.
2. Open your profile menu, **API keys**, and create a key with access to text to speech, speech to text, voices and user. Copy it.
3. You do not need to copy voice ids. The command offers three Egyptian Arabic voices from the Voice Library (Abdullah, Hazem, Mr. Momen) and one English voice (Daniel) by number, and also accepts the id of any other voice (20 letters and digits: **Voices**, the voice, **Copy voice ID**). You may listen to the Arabic ones first in **Voices**, **Voice library**.

**ngrok** (the tunnel)

1. Go to ngrok.com and sign up (free). In the dashboard, under **Getting Started**, open **Your Authtoken** and copy it.
2. Under **Domains** claim your one free domain (it looks like `something.ngrok-free.app`). Copy it.
3. Click **Download**, choose macOS and download the `.zip`. Leave it in Downloads and do not open it.
4. Press Run, then click into the Terminal panel. It installs ngrok from Downloads and asks for the authtoken (hidden) and the domain.

```bash
~/Horus/install-ngrok
```

Now enter the voice settings. Press Run and answer in the Terminal panel. It asks nine things: the Recall region (type 3 for eu-central-1), the Recall key, the Anthropic key, the ElevenLabs key (all hidden), the Arabic voice, the English voice, then it turns the tunnel on by itself, then an optional Recall webhook secret (skip it by pressing Enter; Horus then reads the bot's status every few seconds) and an optional MeetStream key for the fallback (press Enter). If the voice software is missing it offers to install it. Then it asks each service whether its key is accepted, runs a self-test in which Horus hears two short lines and answers them (about a minute, a few hundred characters of ElevenLabs and a little Anthropic credit, no meeting joined), and only if both pass does it set meetings to use the voice.

```bash
~/Horus/configure-voice
```

### Step 7. Zoom (optional)

Skip this unless a client insists on Zoom. Google Meet needs nothing more. For Zoom you need a Zoom Pro account for the host and a Server-to-Server OAuth app; Part H of `backend/src/horus_calendar/SETUP.md` lists the clicks. Then run `~/Horus/configure-calendar` again and answer the four Zoom questions.

### Step 8. The Claude sign-in the autopilot needs

The autopilot and the intake watcher start Horus through Claude's command-line tool, which must be signed in once, with the same account as the Claude app. Press Run, then click into the Terminal panel. A browser window opens; approve there.

```bash
~/Horus/intake login
```

If the autopilot later says the sign-in expired, run this again.

### Step 9. Check that everything is ready

```bash
~/Horus/check
```

It lists what is ready and what is missing, part by part: mailbox, language and autonomy of each engagement, calendar, meeting services, voice, keys, ngrok, tunnel, website and intake, plugin. The mailbox and voice checks sign in and ask each service whether its key is accepted; values are never shown and nothing is sent. A missing Zoom account or fallback service does not count as a problem. The last line is "Everything Horus needs is ready." or "Needs attention:" with the parts to fix; each part says what to do.

### Step 10. The plugin itself

The Horus plugin is installed on this Mac. After any update of Horus, press Run, then start a new session (open sessions keep the old version):

```bash
~/Horus/install-plugin
```

---

## Part B. Your first live meeting test (15 minutes)

Do this once before any real meeting. You host a short Google Meet or Zoom call; Horus asks to join, says that it is an AI agent, asks for consent, holds a short exchange and says goodbye by itself after about four minutes. Nothing is written to any engagement.

1. At meet.google.com click **New meeting**, then **Start an instant meeting**. Copy the link from the address bar (three groups of letters). Stay in the meeting with your microphone on. The tunnel is already on; `~/Horus/tunnel` confirms it.
2. Press Run, then click into the Terminal panel. It asks for the link; paste it and press Enter. The exchange is in Arabic.

```bash
~/Horus/test-meeting
```

For the same test in English:

```bash
~/Horus/test-meeting --english
```

A participant called **Horus AI (recording)** asks to join. Admit it. Its tile shows the Horus mark, «وكيل ذكاء اصطناعي» and a recording notice: that tile is Horus's own page, and it carries Horus's voice. Horus introduces itself, asks whether it may record (say yes, for example «أيوه، موافق»), asks three short questions and says goodbye. Press Control+C to end sooner. The Terminal then prints how long each reply took. Run it a second time and decline consent: Horus should thank you, offer alternatives and leave.

To test presenting as well, add `--present`. Once you have agreed to the recording, Horus shares its screen and presents three slides of the sample deck (a fictional engagement; every figure is marked illustrative), then ends the presentation and carries on the conversation. The shared screen then shows a closing card, «أسئلة ونقاش», until Horus leaves: the share is never stopped mid-meeting. Interrupt it with a question whenever you like. It says goodbye after about six minutes.

```bash
~/Horus/test-meeting --present
```

If the voice link drops during a meeting, Horus's page in the bot opens a new one by itself, usually within a second or two, as often as needed; while it does, the tile reads «جارٍ إعادة الاتصال». If the page has not reconnected within 15 seconds, Horus reloads it in the bot, up to three times per meeting (a drop after the voice has held for two minutes does not count). When the voice is back, Horus says that the audio cut out and picks up where it was, on the same slide if it was presenting. It repeats the disclosure from the start if that was cut off.

**If something goes wrong**

- It stops before sending the bot: it says what is missing. Run `~/Horus/configure-voice` again, or `~/Horus/tunnel` if the tunnel is off.
- Horus never appears: a key is wrong, or the tunnel is off. `~/Horus/check` says which.
- Horus appears but is silent: the ElevenLabs key, plan or voice is wrong, or (rarely) the network blocks the audio. In that case the Terminal says that the audio link never connected and the test ends by itself; a TURN relay in the technical setting `HORUS_VOICE_ICE_SERVERS` fixes it.
- Horus does not hear you: check your microphone in Meet and admit the bot before you speak.
- Nothing happens after you admit it: only the host can admit. Create the meeting yourself.
- Port 8765 is in use: another meeting session is running. Close it and try again.
- The voice drops: the Terminal prints each drop, how long the link had lasted, and when the page connected again. Horus records the link's numbers every 5 seconds in its log, from both ends, so the cause can be read afterwards.
- The voice drops again and again with the page voice: as a fallback, Recall.ai's own voice client can carry the voice instead. Add `HORUS_VOICE_TRANSPORT=recall` to the technical settings and run the test again; with it, the voice dropped repeatedly in the live tests of 15 December 2026.

### The fallback provider

If the voice path ever fails, Horus can hold meetings through the older provider, MeetStream. It needs a MeetStream key (app.meetstream.ai, **Configure**, **API Keys**), which `~/Horus/configure-voice` offers to store, and the setting `HORUS_MEET_PROVIDER=meetstream` in `backend/.env`. Try it with:

```bash
~/Horus/test-meeting --meetstream
```

Horus never switches provider by itself during a meeting. The runbook for that path is `docs/SPIKE-0-live-meetings.md`.

---

## Part C. Running an engagement

### Practise first

A practice engagement called `TEST-2026-000` exists with a fictional request. Nothing in it is real. In the Claude app, Code tab, start a **new session**, pick your home folder, then `Horus`, `engagements`, `TEST-2026-000`, and say: "What is the next step?"

If Horus ever seems not to know it is Horus, type `/horus:horus-method` and press Enter to load its method.

### Start a real engagement

Engagements come in two ways.

**From the website.** A request on horushq.ai becomes an engagement by itself (Part F). The requester's language choice sets the engagement's language.

**By hand.** Press Run, then click into the Terminal panel. It asks for a short code, the engagement name, the client entity, the country as a three-letter code and the scope-of-work file. It shows the details and creates the engagement only after you answer "y". New engagements are in Arabic.

```bash
~/Horus/new-engagement
```

Then start a new session in the engagement's folder (home, `Horus`, `engagements`, the code) and say: "Start the Horus intake from the scope of work in the inbox." After that you do not need to keep a session open: with the autopilot on, Horus carries on by itself.

### What happens next

Horus reads the scope, classifies the problem, picks the pathway and scans the stakeholders across government, the private sector and society. It writes to the client with its questions and a plan built to finish in three to four weeks, and proposes the kick-off meeting. It then schedules the meetings it needs, leads them, analyses (cost-benefit, distribution, sensitivity, simulation), and produces decks and documents. You see each outbound email in your blind copies. The log shows the rest:

```bash
~/Horus/horus events
```

```bash
~/Horus/horus status
```

Run these from a session opened in the engagement's folder, or from any folder when you have only one engagement. With several, open the Terminal panel in the engagement's folder, or put the engagement code first, as in `~/Horus/horus CODE status` with the real code.

### Talk to Horus in plain words

No special commands are needed. Examples: "What is the next step?" "Who are we consulting and why?" "Show me what Horus sent this week." "Where are we against the plan?" Horus answers from the engagement folder.

### Pause an engagement

Pausing stops everything that leaves the engagement: no email is sent and no meeting is joined, until you resume.

```bash
~/Horus/horus pause
```

```bash
~/Horus/horus resume
```

### Switch an engagement to the supervised profile

Under the default profile Horus sends and tells you. Under the **supervised** profile nothing leaves without your yes: emails, interview plans, scheduling, releases and gate decisions wait for approval, and gate meetings are led by a person. Switch with:

```bash
~/Horus/horus settings autonomy --profile supervised
```

Back to the default:

```bash
~/Horus/horus settings autonomy --profile default
```

A third profile, `shadow`, lets Horus run while you only watch. Look at the current levels any time with `~/Horus/horus settings autonomy`.

### Approve what is waiting (supervised profile only)

```bash
~/Horus/horus approvals
```

This lists what waits for you. To approve and send an email in one step, the Terminal shows a preview first and sends nothing:

```text
~/Horus/send COM-004
```

Add `--approve` to record your approval and send it, or `--reject --reason "…"` to return it to Horus. Use the email number shown in the approvals list in place of `COM-004`. `~/Horus/horus approvals --all` also lists what Horus did without asking, with its audit records; you can object to an email there that has not left yet.

### Change the engagement's language

```bash
~/Horus/horus settings language --primary en
```

Use `--primary ar` to go back. The change applies to everything written or spoken from then on. Anything already sent stays as it was.

### Limits Horus keeps without asking

Horus writes only to people recorded in the engagement, or to the original requester. It sends at most 50 emails per engagement and 8 per recipient in any 24 hours; you can change that with `~/Horus/horus settings email --daily-send-cap`, adding a number. A deliverable leaves only after its quality checks pass and the review is settled. Client decisions at the checkpoints are always the client's.

---

## Part D. The autopilot

The autopilot is how engagements keep moving without you. Every two minutes the intake watcher (Part F) asks it to look at each engagement that is switched on. It starts Horus when a reply arrives in the mailbox, when a meeting is due in the next ten minutes, when a time Horus asked for has come, or when unblocked work remains.

Engagements created from the website or from an email are switched on. Engagements created by hand, and earlier ones, are off until you switch them on, or until their client writes: a client's email switches its engagement on, unless you switched it off.

Mail that belongs to no engagement goes to the front desk, an unattended Horus session in `~/Horus/frontdesk` that starts with the first such message. It answers questions about Horus, opens an engagement for a scope of work or a demo request that arrives by email, and passes a misplaced reply to its engagement. Spam gets no answer. You receive a blind copy of every reply. `~/Horus/autopilot status HORUS-FRONTDESK` shows it, and `~/Horus/autopilot off HORUS-FRONTDESK` stops it, after which such mail waits for you. Look at what it is doing:

```bash
~/Horus/autopilot status
```

Switch an engagement on or off. Without a code, the command lists your engagements and asks which one.

```bash
~/Horus/autopilot on
```

```bash
~/Horus/autopilot off
```

Other commands:

- `~/Horus/autopilot pause` stops every engagement from being started until `~/Horus/autopilot resume`. Runs already going finish.
- `~/Horus/autopilot stop` asks the run on one engagement to stop now.
- `~/Horus/autopilot run` starts one pass on an engagement now.
- `~/Horus/autopilot log` shows what it did, run by run.
- `~/Horus/autopilot mail` lists the emails that matched no engagement: those it handed to the front desk and those it left for you.
- `~/Horus/autopilot budget` shows or sets the limits: runs per day (12 per engagement by default), self-started continuation runs (8), turns per run (120), the gap between continuations (20 minutes) and quiet hours (none by default, so Horus works around the clock; `22:00-07:00` rests it at night, meetings exempt).

To stop one engagement from sending or joining anything, use `~/Horus/horus pause` (Part C).

The autopilot runs only while the Mac is awake and signed in. If the Mac sleeps, work resumes when it wakes. Each run uses your Claude subscription, so the limits above also protect your allowance.

---

## Part E. Meetings

Horus handles meetings from start to finish.

- **Scheduling.** Horus proposes times inside working hours (Sunday to Thursday, 09:00 to 17:00 Cairo time), creates the Google Meet or Zoom meeting and sends the invitations itself, in the language of the engagement. It moves or cancels them when a participant asks.
- **Disclosure and consent.** Every meeting opens with Horus saying that it is an AI agent, who it works for, and that the conversation is transcribed. It asks for consent and records the answer before anything else. If someone declines, it thanks them, offers an alternative and leaves.
- **Interviews and workshops.** Horus leads stakeholder interviews from an approved plan with follow-up questions, and can run a group session. In an interview it has a fast model for the first second of a reply and its deeper `interviewer` agent behind it for facts and judgement. When a question needs checking, it says so in a natural phrase and answers a moment later.
- **Presenting.** For a kick-off, steering meeting or readout, Horus shares its screen and walks the deck slide by slide, with the speaker notes it prepared.
- **Afterwards.** It writes the transcript, evidence, actions and decisions into the engagement and sends minutes.

Google Meet usually needs the host to admit "Horus AI (recording)". The invitation says so.

**Watching and steering a live meeting.** Replace `MTG-003` in the examples with the meeting number Horus gave you. `watch` shows the live transcript. `whisper` sends Horus a private instruction for its next question. `pause` makes it wait until `resume`. `leave` ends the meeting with a courteous closing line.

```text
~/Horus/horus meet watch MTG-003
~/Horus/horus meet whisper MTG-003 "Ask about the 2019 pilot"
~/Horus/horus meet pause MTG-003
~/Horus/horus meet resume MTG-003
~/Horus/horus meet leave MTG-003
```

Horus runs one meeting at a time. Before each meeting the tunnel must be on, and the Mac awake. The autopilot checks this and tells you if something is missing.

---

## Part F. The website and automatic intake

The website at horushq.ai is in Arabic at the home page and in English at `/en/`. It has a section on writing a scope of work with templates, a demo section (a scope clip, a sample reply note and a meeting clip, recorded on 2 November 2026 on an earlier version, in English), sample deliverables and a request form. The form has a language choice that sets the engagement's language. A request becomes an engagement without your involvement. Everything runs on Cloudflare's free plan and on this Mac.

### First-time publishing (skip if the site is already live)

1. Create a free account at dash.cloudflare.com and an API token (profile, **API Tokens**, **Create Token**, **Create Custom Token**, name it "Horus deploy"). Add one row each: Account, Workers Scripts, Edit; Account, Workers KV Storage, Edit; Account, Email Routing Addresses, Edit; Account, Account Settings, Read; Zone, Zone, Edit; Zone, DNS, Edit; Zone, Zone Settings, Edit; Zone, Workers Routes, Edit; Zone, Email Routing Rules, Edit. Include your account and all zones. Copy the token; it is shown once.
2. Enter it. The command asks for the token (hidden), the domain (Enter for horushq.ai), the address that should be told about new requests (your own) and, optionally, the account ID.

```bash
~/Horus/configure-site
```

3. Publish. It uploads the site and its intake service and prints what is still needed.

```bash
~/Horus/deploy-site
```

4. Before the first publish you can see what it would do, without a token and without calling anything:

```bash
python3 ~/Desktop/"Project Horus"/web/worker/deploy.py --dry-run
```

5. A first publish has to attach horushq.ai to the site. Either attach the domain in the Cloudflare dashboard (Workers and Pages, the `horus-site` Worker, **Settings**, **Domains and Routes**), or set `HORUS_SITE_DNS=on` in `backend/.env` so the deploy may change DNS records. If the domain is already live, leave both alone.
6. If the domain is not yet at Cloudflare, point its nameservers at the two Cloudflare ones the command printed, wait until Cloudflare says it is active, then run `~/Horus/deploy-site` again. It is safe to repeat, and it checks the live site after publishing. Run it after any change to the site. To look without changing anything:

```bash
~/Horus/deploy-site status
```

**The website and the mail move.** The deploy never touches Cloudflare Email Routing unless `HORUS_SITE_EMAIL_ROUTING=on` is set in `backend/.env`, and even then it refuses unless every MX record of the domain is Cloudflare's. So a redeploy cannot undo the move of the mail to Google. The price: once the mail is at Google, the site's own notification emails to you stop. Requests are still stored, and the intake watcher picks them up by polling, so engagements open as before.

### Turn on automatic intake

Turn it on only after the Horus mailbox works (Part A, steps 3 and 4): every new request is answered from that mailbox. Check first:

```bash
~/Horus/check
```

Then turn the watcher on. It checks the site every two minutes, also after a restart, and runs the autopilot on each pass.

```bash
~/Horus/intake on
```

The first time, macOS asks whether **Horus Intake** may access files in your Desktop folder. Click **Allow**. If no question appears and `~/Horus/intake status` says macOS is not letting it read the project folder, open System Settings, Privacy & Security, Files and Folders, Horus Intake, and turn on Desktop Folder.

```bash
~/Horus/intake status
```

`~/Horus/intake off` stops it. `~/Horus/intake log` follows what it does.

Test it end to end. This sends a fictional request to your own site, exactly as a client would, and processes it.

```bash
~/Horus/intake test
```

A folder appears under `Horus/engagements`. You see an acknowledgement in your blind copies, and Horus starts. `~/Horus/intake test --demo` does the same for a demo request.

### What happens when a real request arrives

1. Within two minutes the watcher creates the engagement folder, in the language the requester chose, with the request and the scope document in its inbox.
2. Horus acknowledges the requester from its own mailbox, in that language, and you get the blind copy.
3. The autopilot is switched on for the engagement and starts Horus on Phase 0: it reads the scope, classifies the problem, writes to the client with its questions and plan, and carries on with everything that does not need the client.
4. A Mac notification tells you when a run finishes. From there the engagement runs as in Parts C to E.

If the Mac is asleep or off, requests wait at the site and are picked up when it is back.

To stop the automatic acknowledgement, set `HORUS_INTAKE_AUTO_ACK=0` in `backend/.env`.

---

## Part G. Deliverables

Horus renders decks, documents and the one-to-three page note that goes with every substantive email. They are PDFs in the Horus brand: obsidian and gold, with a clear message as the title of every page, an exhibit on every body page, and a source under every exhibit. Arabic is right to left. Horus checks each render on the page images before anything leaves. Where a deck is to be presented, Horus also keeps a live version it can share on screen.

Everything is saved in the engagement folder under `deliverables`. You can open any PDF from there. An image-backed PowerPoint copy is made on request. If you do not like how something looks, say so in the chat; Horus revises and re-renders.

---

## Part H. Good habits and troubleshooting

- Keys are secret. Never paste them into a chat. If one leaks, create a new one at the service and run the matching `~/Horus/configure…` command.
- `~/Horus/check` is the first thing to run when something seems wrong.
- The project folder sits on your Desktop, which iCloud syncs. Leave the folders `Horus` and `Library/Caches/horus` in your home folder alone. If you move the project folder, run Step 1 and `~/Horus/install-plugin` again.
- After any update to Horus, start a new session.
- Everything Horus knows about an engagement is in that engagement's folder. Nothing is lost if the app is closed.

**Common problems**

- **Emails are not going out.** Run `~/Horus/check` and look under Mail. A wrong app password, or a mailbox that is not the Horus one, is the usual cause. Also check that the engagement is not paused, and that the daily send cap was not reached.
- **An email waits in your queue instead of going out.** Horus refuses to send on its own from a personal address. Make sure `~/Horus/configure` was given the Horus mailbox, then run `~/Horus/send` on the email, or `~/Horus/horus approvals`.
- **Replies from clients are not picked up.** The mailbox must receive mail (Part A, step 3) and the watcher must be running (`~/Horus/autopilot status`, `~/Horus/intake status`). A client's email switches its engagement on by itself, unless you switched it off. `~/Horus/autopilot mail` shows mail it could not match.
- **The autopilot says the sign-in expired.** Run `~/Horus/intake login`, then `~/Horus/autopilot resume`.
- **The autopilot says a usage limit was reached.** If only the most capable model is over its limit, Horus carries on with Opus by itself, and `~/Horus/autopilot status` shows until when. If the limit covers every model, Horus waits for the reset. Extra usage bought in Claude's settings ends the wait sooner; then run `~/Horus/autopilot resume`.
- **Keep the Mac on power.** The watcher keeps the Mac awake while it runs, but only on power. On battery the Mac can sleep, and Horus stops until it wakes.
- **Horus works at night.** There are no quiet hours by default. To rest it at night, run `~/Horus/autopilot budget` and set the quiet hours to `22:00-07:00`; meetings are exempt.
- **A meeting did not start.** Check that the tunnel is on and that `~/Horus/check` shows the voice settings as ready. Try `~/Horus/test-meeting`. As a last resort use the fallback provider (Part B).
- **No Google Meet link was created.** Run `~/Horus/configure-calendar`; it checks the sign-in and says what is missing.
- **Anything else.** Paste the last lines from the Terminal into a chat with Horus and ask for help. Never paste a key.

## Part I. Glossary

| Word | Meaning |
|---|---|
| Horus | The AI agent: it runs the engagement in the Claude app and through its own mailbox and meetings |
| Principal | The main Horus session that does the work and directs its workers |
| Operator (Supervisor) | You: the person who can pause, switch profiles, approve under the supervised profile and intervene |
| Autonomy profile | How much Horus does without asking: `default` (it acts and tells you), `supervised` (you approve what leaves), `shadow` (you only watch) |
| Autopilot | The background job that resumes Horus on an engagement when there is a reason |
| Pathway | The kind of policy work the engagement needs: regulatory, strategy, institutional, delivery, investment case or service design |
| Checkpoint (client) | A decision point where the client confirms the direction before the next phase |
| Checkpoint (session) | The note Horus writes at the end of a run so the next one continues seamlessly |
| Note | The one-to-three page PDF that accompanies a substantive email |
| Tunnel | The internet door that lets the voice service be reached during meetings |
| Engagement folder | The folder under `Horus/engagements` holding everything about one project |
| Tier 0, 1, 2 | Deliverables for the minister, for the steering committee, and for the project team |
