"""Horus realtime voice runtime.

One session per meeting. A meeting bot (Recall.ai) carries the audio and the shared screen; a realtime
pipeline (Pipecat) listens, decides and speaks. Two tiers share the work:

- the fast tier is a small Claude model with thinking off, on the audio path. It answers only from the
  brief it was given, and hands everything else over;
- the slow tier is the Horus `interviewer` agent, off the audio path. It watches the transcript through
  the horus-meet tools, briefs the fast tier, answers what was handed over, and writes the records.

Modules: `lines` (every scripted spoken line, for review), `prompt` (the fast tier's instructions and
tools), `delegation` (the channel between the tiers), `presenter` (the shared deck), `recall` (the bot),
`session` (state, gates, events), `pipeline` (the audio path), `app` (the HTTP service), `client`
(what horus-meet uses to drive it), `selftest` (check and self-test).
"""

__version__ = "0.1.0"
