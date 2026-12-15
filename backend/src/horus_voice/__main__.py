"""Command line of the voice runtime (`horus-voice`, or `python -m horus_voice` until the console script exists).

    horus-voice check [--connect]           what is configured and what is missing, in plain words;
                                            --connect also checks each key with its service (free reads)
    horus-voice selftest [--language en]    one short exchange through the real audio path, no meeting
    horus-voice serve [--host --port]       run the service (the meeting tools start it by themselves)
    horus-voice meeting-test <meeting link> the founder's live test in a meeting they host
    horus-voice verify-key <service>        one key, read from standard input, checked with its service before
                                            configure-voice saves it (recall, anthropic or elevenlabs; free)
    horus-voice add-voice <voice id>        make a chosen voice usable: a voice-library voice is added to the
                                            ElevenLabs account once; prints VOICE_ID=<the id to keep>
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from typing import Optional

from .config import VoiceSettings


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="horus-voice", description="Horus realtime voice runtime.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("check", help="say what is configured and what is missing for a live meeting")
    p.add_argument("--connect", action="store_true", help="also check each key and voice with its service (free, read-only requests)")
    p = sub.add_parser("selftest", help="one short exchange through the real audio path, without a meeting")
    p.add_argument("--language", choices=("ar", "en"), default="ar")
    p.add_argument("--turns", type=int, choices=(1, 2), default=2, help="1: one reply; 2: also a hand-over (default)")
    p.add_argument("--fake", action="store_true", help="use the labelled fakes for every paid service (no network)")
    p.add_argument("--require-real", action="store_true", help="fail when any part ran on a labelled fake because a key is missing")
    p = sub.add_parser("serve", help="run the voice service")
    p.add_argument("--host", default=None, help="address to listen on (default HORUS_VOICE_HOST, 127.0.0.1)")
    p.add_argument("--port", type=int, default=None, help="port (default HORUS_VOICE_PORT, then HORUS_MEET_LOCAL_PORT, 8765)")
    p.add_argument("--idle-exit", type=float, default=0.0, help="stop after this many seconds without a meeting or a request (0: never)")
    p = sub.add_parser("verify-key", help="check one key, read from standard input, with its service (free, read-only)")
    p.add_argument("service", choices=("recall", "anthropic", "elevenlabs"))
    p = sub.add_parser("add-voice", help="make a chosen ElevenLabs voice usable (a voice-library voice is added to the account once)")
    p.add_argument("voice_id")
    p = sub.add_parser("meeting-test", help="send Horus into a meeting you host for a short live test")
    p.add_argument("url", help="the https link of the meeting")
    p.add_argument("--language", choices=("ar", "en"), default="ar")
    p.add_argument("--minutes", type=float, default=None, help="length of the exchange before Horus closes (default 4, or 6 with --present)")
    p.add_argument("--name", default=None, help="the bot's display name (default HORUS_BOT_NAME)")
    p.add_argument("--present", action="store_true", help="also share the screen and present three slides of the sample deck once consent is recorded")
    return parser


async def _meeting_test(settings: VoiceSettings, args: argparse.Namespace) -> int:
    from .client import VoiceServiceError, ensure_service
    from .livetest import install_stop_handler, meeting_test

    if not args.url.lower().startswith("https://"):
        print("The meeting link must start with https://")
        return 2
    try:
        client = await ensure_service(settings, language=args.language)
    except VoiceServiceError as exc:
        print(str(exc))
        return 2
    deck = None
    if args.present:
        from .livetest import sample_deck

        print("Preparing the sample deck for the screen share...")
        try:
            deck = sample_deck(settings.home / "live-tests" / "sample-deck", args.language)
        except Exception as exc:
            print(f"The sample deck could not be prepared, so this test cannot present: {exc}")
            await client.aclose()
            return 1
    from .livetest import line_advice, line_check

    print("Checking the internet line (5 seconds)...")
    for said in line_advice(await line_check()):
        print(said)
    minutes = args.minutes if args.minutes is not None else (6.0 if args.present else 4.0)
    stop = asyncio.Event()
    install_stop_handler(stop)
    try:
        final = await meeting_test(client, args.url, language=args.language, minutes=minutes, bot_name=args.name, record_dir=settings.home / "live-tests", stop=stop, deck=deck)
    except VoiceServiceError as exc:
        print(f"The test could not run: {exc}")
        return 1
    except asyncio.CancelledError:  # Control+C a second time
        print("Stopped without waiting. If the bot is still in the meeting, remove it there.")
        return 1
    finally:
        await client.aclose()
    return 0 if final.get("state") == "ended" and (final.get("latency") or {}).get("turns") else 1


def _quiet_framework() -> None:
    """The realtime framework logs a banner, transcripts and prompts; Horus keeps them off the screen."""
    try:
        from loguru import logger

        logger.remove()
        logger.add(sys.stderr, level="ERROR", format="{time:HH:mm:ss} {level} {message}")
    except ImportError:
        pass


def main(argv: Optional[list[str]] = None) -> int:
    args = _parser().parse_args(argv)
    settings = VoiceSettings.load()
    if args.command in ("selftest", "serve", "meeting-test"):
        _quiet_framework()
    if args.command == "check":
        from .selftest import run_check

        return run_check(settings, connect=args.connect)
    if args.command == "selftest":
        try:
            from .selftest import run_selftest
        except ImportError as exc:
            print(str(exc))
            return 2
        results = asyncio.run(run_selftest(settings, language=args.language, turns=args.turns, force_fakes=args.fake))
        replied = bool(results["turns"]) and all(t.get("replied") for t in results["turns"])
        return 0 if replied and (not args.require_real or all((results.get("real") or {}).values())) else 1
    if args.command == "serve":
        from .app import serve

        serve(settings, host=args.host, port=args.port, idle_exit_s=args.idle_exit or None)
        return 0
    if args.command == "meeting-test":
        return asyncio.run(_meeting_test(settings, args))
    if args.command == "verify-key":
        from .selftest import verify_key

        code, words = verify_key(settings, args.service, sys.stdin.readline())
        print(words)
        return code
    if args.command == "add-voice":
        from .selftest import ensure_voice

        code, words, voice_id = ensure_voice(settings, args.voice_id)
        print(words)
        if code == 0:
            print(f"VOICE_ID={voice_id}")
        return code
    return 2


if __name__ == "__main__":
    sys.exit(main())
