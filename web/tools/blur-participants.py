#!/usr/bin/env python3
"""Blur the pictures and names of the meeting's other participants (everyone but Horus) in the website's demo clips
and their posters, in place.

    backend/uvw run --no-sync python web/tools/blur-participants.py

Run it after web/tools/make-media.py: the clips on the site must never show a participant's picture or name. It needs
PyAV and Pillow, which the backend environment has. The video is encoded again with make-media.py's settings and the
audio is copied untouched.

The boxes and the times below were measured on every view of the current cut (the three-tile grid, the close-up on
Horus's tile, the shared deck with Meet's small window, and the scope form): change make-media.py's cuts and they must
be measured again. What is blurred: each participant's photo or letter avatar and name, the avatars at the top right,
the "(You, presenting)" bar and the name typed into the scope form. The spoken words and their captions are left as
recorded."""
import os
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

import av
from PIL import Image, ImageDraw, ImageFilter

MEDIA = Path(__file__).resolve().parent.parent / "assets" / "media"

# (x0, y0, x1, y1, shape, blur radius) in the 1280x720 frame
TILES = [
    (162, 297, 277, 409, "ellipse", 14),   # left tile: the participant's photo
    (20, 591, 142, 620, "rect", 9),        # left tile: name
    (1001, 293, 1120, 412, "ellipse", 14), # right tile: the letter avatar, with its speaking ring
    (861, 591, 984, 620, "rect", 9),       # right tile: name
    (1179, 11, 1210, 41, "rect", 6),       # top right: the participants' avatars
]
ZOOM = [(0, 365, 62, 525, "rect", 12), (1222, 365, 1280, 525, "rect", 12)]  # the neighbours' avatars at the edges
DECK = [
    (986, 281, 1226, 315, "rect", 9),      # "<name> (You, presenting)" with its avatar
    (1150, 370, 1243, 465, "ellipse", 14), # the letter avatar
    (1130, 476, 1240, 510, "rect", 9),     # the name under the tile
]
FORM = [(624, 404, 864, 437, "rect", 9)]  # "Your name and role", as typed


def meeting_boxes(t):
    """The meeting clip's views: grid until the close-up at 19.30 s, the dip to black between parts at about 21.05 s,
    the grid again, then the deck from 25.83 s."""
    if t < 19.299:
        return TILES
    if t < 20.95:
        return ZOOM
    if t < 21.20:
        return ZOOM + TILES
    if t < 25.832:
        return TILES
    return DECK


def scope_boxes(t):
    return FORM if 2.59 <= t < 6.09 else []  # the filled-in form is on screen from 2.60 s to 6.07 s


def blur(img, boxes):
    W, H = img.size
    for x0, y0, x1, y1, shape, r in boxes:
        pad = 3 * r
        X0, Y0, X1, Y1 = max(0, x0 - pad), max(0, y0 - pad), min(W, x1 + pad), min(H, y1 + pad)
        region = img.crop((X0, Y0, X1, Y1))
        soft = region.filter(ImageFilter.GaussianBlur(r)).filter(ImageFilter.GaussianBlur(r))
        mask = Image.new("L", region.size, 0)
        d = ImageDraw.Draw(mask)
        (d.ellipse if shape == "ellipse" else d.rectangle)((x0 - X0, y0 - Y0, x1 - X0, y1 - Y0), fill=255)
        region.paste(soft, (0, 0), mask.filter(ImageFilter.GaussianBlur(2)))
        img.paste(region, (X0, Y0))
    return img


def clip(name, boxes_at):
    path = MEDIA / (name + ".mp4")
    fd, tmp = tempfile.mkstemp(suffix=".mp4", dir=MEDIA)
    os.close(fd)
    src = av.open(str(path))
    vin, ain = src.streams.video[0], src.streams.audio[0]
    dst = av.open(tmp, "w", format="mp4", options={"movflags": "+faststart"})
    vout = dst.add_stream("libx264", rate=Fraction(30, 1))
    cc = vout.codec_context
    cc.width, cc.height, cc.pix_fmt = vin.codec_context.width, vin.codec_context.height, "yuv420p"
    cc.gop_size = 60
    cc.options = {"preset": "slow", "crf": "25", "profile": "high", "level": "3.1", "keyint_min": "30"}
    vout.time_base = vin.time_base
    aout = dst.add_stream_from_template(ain)
    for packet in src.demux(vin, ain):
        if packet.stream is ain:
            if packet.dts is not None:
                packet.stream = aout
                dst.mux(packet)
            continue
        for frame in packet.decode():
            img = blur(frame.to_image(), boxes_at(float(frame.pts * vin.time_base)))
            out = av.VideoFrame.from_image(img).reformat(format="yuv420p")
            out.pts, out.time_base = frame.pts, frame.time_base
            for p in vout.encode(out):
                dst.mux(p)
    for p in vout.encode(None):
        dst.mux(p)
    dst.close()
    src.close()
    os.replace(tmp, path)


def poster(name, boxes):
    path = MEDIA / (name + ".webp")
    blur(Image.open(path).convert("RGB"), boxes).save(path, "WEBP", quality=82, method=6)


def main():
    if not (MEDIA / "demo-meeting.mp4").exists():
        sys.exit("no clips in " + str(MEDIA))
    poster("demo-meeting", TILES)  # the posters are frames of the grid and of the filled-in form
    poster("demo-scope", FORM)
    clip("demo-scope", scope_boxes)
    clip("demo-meeting", meeting_boxes)
    for p in sorted(MEDIA.iterdir()):
        if p.suffix in (".mp4", ".webp"):
            print("%-28s %8.1f KB" % (p.name, p.stat().st_size / 1024.0))


if __name__ == "__main__":
    main()
