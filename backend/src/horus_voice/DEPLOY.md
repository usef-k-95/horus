# Running the voice service on a cloud host

Today the service runs on the operator's Mac: the meeting tools start it on port 8765 and the existing
tunnel (~/Horus/tunnel) gives it its public https address. For client meetings a small cloud host is
better: a steady uplink (recognition alone needs about 45 KB/s up per meeting), and an address that does
not change, so status webhooks can be used. Nothing is deployed by Horus itself; this note is for when the
founder decides to move it.

## What the host needs

- A virtual machine with a public IP address (2 vCPU and 2 GB of memory hold several meetings). Not a
  request-based container platform: the bot's audio is a WebRTC connection that needs inbound UDP.
- Inbound TCP 443 for the https address (a reverse proxy such as Caddy in front of port 8765, with a
  certificate for a name like voice.horushq.ai), and inbound UDP 1024 to 65535 for media. The bot's voice
  runs in Horus's own page inside the bot (its camera tile, voice "page"); that page fetches itself and
  posts its WebRTC offer and its log over the same https address, so the proxy must pass
  `/stage/<token>/voice/offer` and `/stage/<token>/voice/log` (POST) as well as the pages. If the provider
  only allows a narrow UDP range, run a TURN server and set HORUS_VOICE_ICE_SERVERS.
- A region close to the Recall region in use (RECALL_REGION) and to the meeting participants.

## Settings (in voice.env on the host, mode 600)

RECALL_API_KEY, RECALL_REGION, RECALL_WEBHOOK_SECRET, ANTHROPIC_API_KEY, ELEVENLABS_API_KEY,
ELEVENLABS_VOICE_ID_AR, ELEVENLABS_VOICE_ID_EN, HORUS_VOICE_PUBLIC_URL (the https address),
HORUS_VOICE_CONTROL_TOKEN (a long random value; the same value goes into backend/.env on the Mac),
optionally HORUS_VOICE_ICE_SERVERS, HORUS_VOICE_FAST_MODEL, HORUS_VOICE_TURN, HORUS_VOICE_TRANSPORT
(page, the default, or recall for Recall.ai's own voice client).

On the Mac, set HORUS_VOICE_URL to the host's https address and HORUS_VOICE_CONTROL_TOKEN to the same
token. The meeting tools then use the remote service and no longer start a local one.

## Status webhooks

With a stable address, add a webhook in the Recall dashboard (region of the key) pointing at
`<HORUS_VOICE_PUBLIC_URL>/recall/webhook` for the bot status events, and put its signing secret
(`whsec_...`) in RECALL_WEBHOOK_SECRET. Without it the service reads the bot status a few times while it
waits to be admitted, which works but reacts more slowly.

## What the host stores

Nothing that outlives a meeting. Transcripts and records are written on the engagement side from the
session's events; the service keeps a finished session in memory for an hour and then forgets it. Logs
carry no transcript text. Recall is asked to keep nothing (zero data retention).

## Build and run

From the backend folder:

    docker build -f src/horus_voice/Dockerfile -t horus-voice .
    docker run -d --name horus-voice --network host --restart unless-stopped --env-file voice.env horus-voice

Check it from the Mac with `horus-voice check` (with HORUS_VOICE_URL set it reports the remote service).
