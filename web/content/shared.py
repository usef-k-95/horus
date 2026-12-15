# -*- coding: utf-8 -*-
"""Facts shared by both languages: the demo clips and what is said in them.

Times are seconds inside each clip (web/assets/media, cut by web/tools/make-media.py). The English text is what the
recording says, as its burned-in captions show it. Arabic renderings live in ar.py under demo.lines; build.py turns
them into the Arabic subtitle tracks."""

CONTACT = "horus@horushq.ai"
# the footer's telephone numbers: (the number dialled, the number as shown)
PHONES = [("+201068800305", "+20 10 6880 0305"), ("+971564777631", "+971 56 477 7631")]
SITE_URL = "https://horushq.ai"

CLIPS = {
    "scope": {"video": "demo-scope.mp4", "poster": "demo-scope.webp", "seconds": 11.7},
    "meeting": {"video": "demo-meeting.mp4", "poster": "demo-meeting.webp", "seconds": 49.5},
}
MEDIA_SIZE = (1280, 720)

# clip: [(id, speaker, start, end, English as spoken)]
LINES = {
    "scope": [
        ("s1", "client", 0.05, 2.40, "I will attach the scope of work over here"),
        ("s2", "client", 2.50, 4.50, "and we send the scope of work."),
        ("s3", "client", 4.90, 5.95, "It says “received.”"),
        ("s4", "client", 6.00, 11.60, "Horus is reading the scope and will reply with engagement plan within one working day."),
    ],
    "meeting": [
        ("m1", "horus", 0.05, 3.25, "Good evening, Your Excellency, and thank you all for joining."),
        ("m2", "horus", 3.75, 8.25, "I am Horus, an AI participant working with the project team."),
        ("m3", "horus", 8.45, 15.80, "May I ask Mr. Kassem to confirm, on behalf of everyone present, that we may proceed on that basis."),
        ("m4", "client", 16.30, 18.90, "Thanks, Horus. So yes, we’re in the room together."),
        ("m5", "horus", 19.45, 20.95, "Thank you, Mr. Kassem."),
        ("m8", "horus", 21.23, 25.98, "Your Excellency, I will take you through the kickoff pack page by page."),
        ("m9", "horus", 26.33, 33.83, "Every one of those documents expresses one prior choice: how much authority the Board holds."),
        ("m10", "horus", 34.53, 39.28, "The engagement settles that question first, and the documents follow from it."),
        ("m11", "horus", 39.83, 46.73, "Five facts from Mr. Kassem’s email of this morning, and I thank him for the completeness of the reply."),
        ("m12", "client", 46.98, 49.33, "Thank you very much, Horus. Great work."),
    ],
}
