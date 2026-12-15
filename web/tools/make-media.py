#!/usr/bin/env python3
"""Cut the website's two demo clips and their posters from the recorded demo of 2 November 2026.

    python3 web/tools/make-media.py --ffmpeg /path/to/ffmpeg --source /path/to/20261112_Horus_Demo_vFinal.mp4

Writes into web/assets/media/. The results are committed, so this only needs to run again when a cut changes.
Then run web/tools/blur-participants.py: the clips must never show the other participants' pictures or names.
The recording itself is not in the repository. Any ffmpeg with libx264, aac and libwebp works (system python3, 3.9+).

What is kept, in seconds of the source (1920x1080, 30 fps, 2:36):

  demo-scope     25.53 - 37.20   step 01, the scope form being filled in and the "Received" line
  demo-meeting    4.00 - 12.30   step 05, Horus greets the room and introduces itself
               + 98.70 - 111.45  the consent exchange
               + 121.62 - 150.00 pages 3 and 4 of the kickoff pack

What is left out, and why (do not widen a cut without looking at every frame around it):

  12.4 - 14.0 and 20.0 - 25.5    the old tagline ("AI-native policy advisory") and the old home page
  15.0 - 19.0                    a caption that calls for "a consulting company"
  37.3 - 46.6, 64 - 81, 85 - 89  the operator's console
  46.7 - 58.4                    Horus's first email, written by an earlier version (step 02 shows today's note)
  58.5 - 63.0                    the client's reply (given as text on the page instead)
  82 - 84 and 90.0 - 93.03       emails that carry a meeting link and a supervisor's signature
  93.03 - 95.6                   the kickoff pack of an earlier version (step 04 shows a page of today's deck)
  95.6 - 98.7                    waiting for Horus to join
  111.45 - 121.62                Horus lists the attendees by name and title (cut in silence on both sides)
  150.0 - 156.0                  the closing card (its notes are on the page, in both languages)

The second part of the meeting clip opens under a "16 MINUTES LATER" badge that the recording shows after the
wait for Horus to join. With the wait removed the badge would say something untrue, so the same corner of the
frame taken a second later (badge gone, nothing else changed) is laid over it until it disappears. Each join is a
dip to black (the view zooms between the second and third parts). The page says what was cut.
"""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "assets" / "media"
SIZE = "1280:720"
VIDEO = ["-c:v", "libx264", "-preset", "slow", "-crf", "25", "-pix_fmt", "yuv420p", "-profile:v", "high",
         "-level", "3.1", "-g", "60", "-keyint_min", "30", "-movflags", "+faststart", "-map_metadata", "-1",
         "-map_chapters", "-1"]
AUDIO = ["-c:a", "aac", "-b:a", "64k", "-ac", "1", "-ar", "48000"]

# name: (start, end) of one continuous take
SINGLE = {"demo-scope": (25.533, 37.200)}
MEETING = [(4.000, 12.300), (98.700, 111.450), (121.620, 150.000)]
BADGE = {"part": 1, "clean_at": 100.60, "x": 1490, "y": 12, "w": 420, "h": 90, "until": 2.0}  # see the note above
# posters, name: (second in the source, webp quality). The sample pages of steps 02 and 04 come from web/tools/make-samples.py
STILLS = {"demo-scope": (29.6, 82), "demo-meeting": (10.5, 82)}


def run(ffmpeg, args):
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y"] + args
    if subprocess.run(cmd).returncode != 0:
        sys.exit("ffmpeg failed: " + " ".join(cmd))


def fades(length, first=0.15, last=0.25):
    return "fade=t=in:st=0:d=%.2f,fade=t=out:st=%.3f:d=%.2f" % (first, length - last, last)


def afades(length):
    return "afade=t=in:st=0:d=0.03,afade=t=out:st=%.3f:d=0.07" % (length - 0.08)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ffmpeg", required=True)
    ap.add_argument("--source", required=True, help="the recorded demo (mp4)")
    a = ap.parse_args()
    src = a.source
    OUT.mkdir(parents=True, exist_ok=True)
    scale = "fps=30,scale=%s:flags=lanczos,setsar=1" % SIZE

    for name, (start, end) in SINGLE.items():
        n = end - start
        run(a.ffmpeg, ["-ss", "%.3f" % start, "-t", "%.3f" % n, "-i", src, "-vf", scale + "," + fades(n),
                       "-af", afades(n)] + VIDEO + AUDIO + [str(OUT / (name + ".mp4"))])

    with tempfile.TemporaryDirectory() as tmp:
        patch = str(Path(tmp) / "patch.png")
        b = BADGE
        run(a.ffmpeg, ["-ss", "%.2f" % b["clean_at"], "-i", src, "-frames:v", "1", "-update", "1",
                       "-vf", "crop=%d:%d:%d:%d" % (b["w"], b["h"], b["x"], b["y"]), patch])
        inputs, graph, joined = [], [], ""
        last = len(MEETING) - 1
        for i, (start, end) in enumerate(MEETING):
            n = end - start
            inputs += ["-ss", "%.3f" % start, "-t", "%.3f" % n, "-i", src]
            fade = fades(n, 0.2 if i == 0 else 0.25, 0.3 if i == last else 0.25)
            if i == b["part"]:  # the badge corner, covered by the clean patch (the last input) for its first seconds
                graph += ["[%d:v]fps=30[b%d]" % (i, i),
                          "[b%d][%d:v]overlay=x=%d:y=%d:enable='lt(t,%.1f)':shortest=1[p%d]" % (i, len(MEETING), b["x"], b["y"], b["until"], i),
                          "[p%d]scale=%s:flags=lanczos,setsar=1,%s[v%d]" % (i, SIZE, fade, i)]
            else:
                graph.append("[%d:v]%s,%s[v%d]" % (i, scale, fade, i))
            graph.append("[%d:a]%s[a%d]" % (i, afades(n), i))
            joined += "[v%d][a%d]" % (i, i)
        graph.append("%sconcat=n=%d:v=1:a=1[v][a]" % (joined, len(MEETING)))
        run(a.ffmpeg, inputs + ["-loop", "1", "-framerate", "30", "-i", patch, "-filter_complex", ";".join(graph),
                               "-map", "[v]", "-map", "[a]"] + VIDEO + AUDIO + [str(OUT / "demo-meeting.mp4")])

    for name, (at, quality) in STILLS.items():
        run(a.ffmpeg, ["-ss", "%.2f" % at, "-i", src, "-frames:v", "1", "-update", "1", "-vf", "scale=%s:flags=lanczos" % SIZE,
                       "-c:v", "libwebp", "-quality", str(quality), "-compression_level", "6", str(OUT / (name + ".webp"))])

    for p in sorted(OUT.iterdir()):
        if p.suffix in (".mp4", ".webp"):
            print("%-28s %8.1f KB" % (p.name, p.stat().st_size / 1024.0))


if __name__ == "__main__":
    main()
