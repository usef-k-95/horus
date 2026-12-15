# -*- coding: utf-8 -*-
"""English content of the website (served at /en/). Same keys as ar.py; build.py refuses to build if they drift.

British spelling. Strings may carry inline HTML."""

LANG = "en"
DIR = "ltr"
OTHER = {"lang": "ar", "label": "العربية", "title": "النسخة العربية"}

C = {
    "site": {
        "name": "Horus",
        "title": "Horus | An AI agent for government decision-making",
        "description": "Horus does comprehensive policy analysis and gives decision makers the evidence, options and recommendations to act on. An engagement starts from a scope of work and is complete in three to four weeks.",
        "og_alt": "Horus: an AI agent for government decision-making",
        "skip": "Skip to content",
        "menu": "Menu",
        "home": "Home",
        "lockup_alt": "Horus",
    },
    "nav": [
        ("what", "What it delivers"),
        ("how", "How it runs"),
        ("demo", "Demo"),
        ("deliverables", "Deliverables"),
        ("scope", "Scope of work"),
    ],
    "cta": {"send": "Send a scope of work", "demo": "Request a demo", "watch": "See the demo"},

    # ------------------------------------------------------------------ hero
    "hero": {
        "h1": "An AI agent for government <span class=\"nb\">decision-making.</span>",
        "lead": "It does comprehensive policy analysis and gives decision makers the evidence, options and recommendations to act on.",
        "sub": "An engagement starts from a scope of work as your institution writes it, not from a question typed into a chat box. Horus runs the engagement end to end, and you decide at every checkpoint.",
        "motto": "Horus recommends; the client decides.",
        "seal_alt": "",
    },
    "stats": [
        {"n": "3–4", "unit": "weeks", "label": "for an engagement that usually takes three months", "src": "From the scope of work to the final recommendation"},
        {"n": "6", "unit": "checkpoints", "label": "each approved by the client before the next one begins", "src": "Horus recommends; the client decides"},
        {"n": "1–3", "unit": "pages", "label": "in the note sent with Horus’s first reply, within one working day of the scope arriving", "src": "The first reply, on every engagement"},
        {"pre": "under", "n": "4", "unit": "hours", "label": "from sending the scope to a kickoff meeting that Horus presented itself", "src": "Recorded demo, 15:17 to 19:13"},
    ],

    # ------------------------------------------------------------------ 01 what Horus delivers
    "what": {
        "eyebrow": "What Horus delivers",
        "title": "Horus delivers what a decision needs: documented evidence, appraised options and a clear recommendation",
        "cards": [
            {"h": "Evidence", "p": "Everything written on the question and everything said about it: legislation, data, studies and international experience, and each party’s position in its own words. Every figure traces to its source.",
             "outs": "Evidence base · source register · meeting records"},
            {"h": "Options", "p": "Real options that could be implemented, all appraised on one baseline and one set of assumptions: cost and benefit, the effect on each group, the risks and the feasibility.",
             "outs": "Cost-benefit analysis · impact simulation · options comparison"},
            {"h": "Recommendations", "p": "One clear recommendation with its reasons and the conditions for it to work, together with the implementation plan, the communication plan and everything the decision maker needs to see in order to decide.",
             "outs": "Recommendation memo · implementation plan · communication plan"},
        ],
    },

    # ------------------------------------------------------------------ 02 why it is better
    "why": {
        "eyebrow": "Why it is better",
        "title": "Six reasons Horus’s analysis is more complete, and faster, than the usual way",
        "col_reason": "Reason",
        "col_usual": "The usual way",
        "col_horus": "With Horus",
        "rows": [
            {"h": "It reads the whole record",
             "usual": "What time allows is read: a sample of the documents and the best-known studies.",
             "horus": "Horus reads everything in scope, legislation, reports, data and comparable experience elsewhere, before the first meeting."},
            {"h": "It hears every affected group itself",
             "usual": "Whoever is easy to reach is consulted, and views are summarised from memory.",
             "horus": "It identifies the stakeholders in government bodies, the private sector and civil society, asks to meet them, runs the meetings itself and records each position against the party that holds it."},
            {"h": "It appraises every option, not only the favoured one",
             "usual": "The preferred option is studied in depth; the others are mentioned for comparison.",
             "horus": "Cost-benefit analysis and impact simulation for every option, on one baseline and one set of assumptions, with the results tested for sensitivity."},
            {"h": "It shows the evidence behind every figure",
             "usual": "Figures on slides that are hard to trace once the work is over.",
             "horus": "Every figure and every claim is tied to a source graded for reliability, so officials review the evidence, not the prose."},
            {"h": "It works in Arabic",
             "usual": "The work is written in another language and then translated, and the precision of legal and administrative terms is lost.",
             "horus": "It reads the documents, writes the deliverables and runs the meetings in Arabic. English is available if you ask for it."},
            {"h": "It delivers in three to four weeks",
             "usual": "Usually three months for a comparable engagement.",
             "horus": "Research, analysis and drafting run in parallel, and the work never stops to wait for a reply or a meeting date. Your decisions set the pace."},
        ],
    },

    # ------------------------------------------------------------------ 03 how an engagement runs
    "how": {
        "eyebrow": "How an engagement runs",
        "title": "An engagement moves through six checkpoints, and Horus does not move past one until the client has approved it",
        "horus_does": "Horus",
        "client_decides": "Client",
        "steps": [
            {"h": "Brief", "does": "Reads the scope of work, asks its questions and sets the course of the engagement.", "decides": "Confirms the brief"},
            {"h": "Kickoff", "does": "Sets the approach, the workplan, the hypotheses and the list of meetings.", "decides": "Approves the plan"},
            {"h": "Diagnostic", "does": "Researches, compares with international experience and meets the stakeholders.", "decides": "Reviews the diagnosis"},
            {"h": "Principles", "does": "Proposes the guiding principles and a short list of options.", "decides": "Sets the principles and criteria"},
            {"h": "Options", "does": "Appraises every option on one baseline and one set of assumptions.", "decides": "Chooses the option"},
            {"h": "Final recommendation", "does": "Writes the recommendation, the implementation plan and the communication plan.", "decides": "Approves the deliverables"},
        ],
        "span": "Three to four weeks",
        "span_from": "Scope of work received",
        "span_to": "Final recommendation",
        "takeaway": "<strong>Horus recommends; the client decides.</strong> Nothing goes out without the approval it requires, and the work does not stop between checkpoints: when a reply or a meeting is late, Horus moves to another part of the engagement.",
        "legend_step": "What Horus does",
        "legend_decision": "The client’s decision",
    },

    # ------------------------------------------------------------------ 04 the demo, step by step
    "demo": {
        "eyebrow": "The demo, step by step",
        "title": "A scope of work arrived at 15:17; at 19:13 Horus was presenting the kickoff meeting itself",
        "lead": "This demo was recorded on a scope of work for the governance of a newly founded organisation’s board of trustees: eight workstreams and twenty-two documents to produce. These are its steps, in one day. The pages shown in steps 02 and 04 are samples from the current version of Horus, on a fictional engagement.",
        "strip": [
            {"t": "15:17", "h": "Scope of work sent"},
            {"t": "15:57", "h": "Horus replies"},
            {"t": "Afternoon", "h": "The client answers", "word": True},
            {"t": "17:57", "h": "Kickoff pack released"},
            {"t": "18:03", "h": "Invitation sent"},
            {"t": "19:13", "h": "Horus presents in the meeting"},
        ],
        "strip_label": "Timeline of the recorded demo",
        "steps": [
            {"id": "scope", "t": "15:17", "h": "The client sends a scope of work",
             "p": "The client sends the scope of work as its institution wrote it, through this website. No questionnaire and no preliminary questions: the document itself is the starting point.",
             "points": ["The file is attached or the text pasted, with the organisation’s name and a contact.", "The receipt appears at once, and Horus starts reading."],
             "media_note": "Recorded on 2 November 2026 on an earlier version of Horus and of this website, in English, with the founder playing the client."},
            {"id": "reply", "t": "15:57", "h": "Horus reads the scope and replies within one working day",
             "p": "Horus replies within one working day with a short email and a PDF note of one to three pages. The note sets out its reading of the problem and of the decision at stake, the plan with its decision points and dates, what it needs from the client and the few questions that remain."},
            {"id": "answers", "t": "Afternoon", "word": True, "h": "The client answers and asks for the kickoff that evening",
             "p": "The client answered the questions and asked for the kickoff meeting to be held at seven that same evening.",
             "points": ["Five facts from the client’s reply changed the plan: who decides, what frames the design, the deadline and the form of the documents."],
             "facts_title": "What the client’s reply changed in the plan",
             "facts_cols": ("What the client said", "What changed in the plan"),
             "facts": [
                 ("The Board’s chair is the sponsor and the decision maker; the project manager is Horus’s counterpart", "Decisions go to the chair at three alignment points"),
                 ("The organisation was created by a founding instrument, which will be shared", "The founding instrument is the first document Horus needs"),
                 ("The first Board meeting must take place before the end of January 2027", "The plan is rebuilt around adoption by 15 January"),
                 ("Nothing exists yet: no executive, strategy, bylaws, organisation chart or funding model", "The mandate statement is written from the founding instrument"),
                 ("The documents are binding instruments and are required in Arabic", "Review by legal counsel, and legal drafting in Arabic"),
             ],
             "facts_src": "From page 4 of the kickoff pack, which Horus presents in the clip below."},
            {"id": "pack", "t": "17:57", "h": "Horus prepares the kickoff pack and sends the invitation",
             "p": "Horus rebuilt the plan around the client’s deadline and released the kickoff pack at 17:57. At 18:03 it sent the invitation and asked to be admitted to the meeting."},
            {"id": "meeting", "t": "19:13", "h": "Horus joins the meeting and presents",
             "p": "Horus joins the meeting, introduces itself, asks the room’s consent to proceed, then takes the room through the kickoff pack page by page and answers what it is asked.",
             "media_note": "Recorded on 2 November 2026 on an earlier version of Horus, in English, with the founder playing the client.",
             "quote_label": "Horus, presenting page 3",
             "quote": "Every one of those documents expresses one prior choice: how much authority the Board holds. The engagement settles that question first, and the documents follow from it.",
             "quote_orig": ""},
        ],
        "clips": {
            "scope": {"title": "Clip: sending the scope of work", "dur": "12 seconds", "alt": "Screen recording: the scope-of-work form is filled in and sent, and the receipt appears."},
            "meeting": {"title": "Clip with sound: Horus runs the kickoff meeting", "dur": "49 seconds", "alt": "Recording of a Google Meet call: Horus greets the room and introduces itself, asks consent to proceed, then presents pages 3 and 4 of the kickoff pack."},
        },
        "transcript": "Transcript",
        "transcript_note": "As spoken in the recording.",
        "speaker": {"horus": "Horus", "client": "Client", "narrator": "Narrator"},
        "live_caption": "Arabic subtitles",
        "note": "Waiting time has been cut from both clips, and from the meeting clip a passage in which Horus lists the attendees. Arabic subtitles have been added; Arabic is now the default language of every engagement.",
        # the recording is in English, so the lines are shown as spoken (see content/shared.py)
        "lines": {},
    },

    # ------------------------------------------------------------------ 05 what you receive
    "receive": {
        "eyebrow": "What you receive",
        "title": "The engagement ends with deliverables ready to put in front of the decision maker",
        "lead": "No drafts waiting for someone to finish them: each deliverable is written for its reader, in the reader’s language, with the evidence behind every figure in it.",
        "list_label": "Delivered in a full engagement",
        "list": [
            ("Recommendation memo", "Two pages for the decision maker: the decision required, the recommendation and its reasons."),
            ("Presentation", "For the committee or the board: one message per slide, and the evidence on every slide."),
            ("Policy paper", "The full analysis: diagnosis, options, appraisal and recommendation."),
            ("Cost-benefit model", "The assumptions, the calculations and the impact simulation, open to review."),
            ("Evidence register", "Every source and its reliability grade; every meeting and what was said in it."),
            ("Implementation and communication plans", "Who does what and when, and what is said to whom."),
        ],
        "samples_label": "Sample deliverables",
        "samples_note": "Illustrative samples from a fictional engagement: an e-invoicing mandate for smaller firms. The figures are for illustration only.",
        "rec_label": "Sample recommendation",
        "enlarge": "Open the image at full size",
    },

    # ------------------------------------------------------------------ 06 six kinds of engagement
    "kinds": {
        "eyebrow": "Six kinds of engagement",
        "title": "Horus runs six kinds of government engagement, all on one method of its own",
        "cards": [
            {"h": "Policy and regulation", "p": "A rule, a mandate, a licensing regime, a reform. Who gains, who pays, what it costs to comply, how it is phased and enforced.", "outs": "Policy paper · impact appraisal · implementation plan"},
            {"h": "Strategy", "p": "A national or sector strategy: objectives, targets, the portfolio of initiatives and the trade-offs between them, appraised for coherence and feasibility.", "outs": "Strategy document · options appraisal · roadmap"},
            {"h": "Institutions", "p": "Mandates, structures and operating models of ministries and agencies: who should do what, with which powers and resources.", "outs": "Institutional review · operating model · transition plan"},
            {"h": "Delivery", "p": "A programme that is behind, over budget or stuck. The diagnosis, the intervention, the owners and the dates.", "outs": "Delivery review · intervention plan · routines"},
            {"h": "Investment", "p": "A project or programme that needs the case for funding: value, cost, affordability, deliverability and the way to procure it.", "outs": "Investment case · financial model · procurement route"},
            {"h": "Public services", "p": "A service for citizens or businesses, redesigned around the people who use it, with the cost to serve and the capability to run it.", "outs": "Service design · cost to serve · capability plan"},
        ],
    },

    # ------------------------------------------------------------------ 07 how to write a scope of work (summary on the home page)
    "scope": {
        "eyebrow": "How to write a scope of work",
        "title": "Eleven things in a scope of work are enough for Horus to start the same day",
        "lead": "Horus does not require a form: it reads the document as your institution wrote it. But a scope that covers these eleven points saves a whole round of clarification.",
        "downloads_label": "Scope-of-work template",
        "downloads_note": "An editable Word file, or a PDF to print.",
    },

    # ------------------------------------------------------------------ 08 deployment and confidentiality
    "deploy": {
        "eyebrow": "Deployment and confidentiality",
        "title": "Horus can run in three ways, and the way is agreed before any sensitive data is used",
        "table_caption": "Three ways to run Horus",
        "live": "Available",
        "rows_label": ["Where data is processed", "Model quality", "Set-up time", "When to use it"],
        "options": [
            {"k": "A", "h": "Frontier models through an enterprise API",
             "cells": ["By the model provider, outside the country", "The strongest models available", "Days", "Public information; first engagements"]},
            {"k": "B", "h": "Hosted in the country",
             "cells": ["In national data centres; data does not leave the country", "Open models, a few months behind the frontier", "Weeks, once hosting is agreed", "Institutional data that must stay in the country"]},
            {"k": "C", "h": "Fully on your premises",
             "cells": ["On the institution’s own machines, offline if required", "The same open models, run locally", "Weeks, with your IT team", "The most sensitive work, and anything that must stay offline"]},
        ],
        "takeaway": "<strong>The way Horus runs is agreed before any sensitive data is used.</strong> A first engagement can start on public information alone.",
        "handling_label": "How engagement material is handled",
        "handling": [
            ("No training on your data", "No engagement’s material is used to train models."),
            ("Each engagement is confidential", "One institution’s material is never used in an engagement for another."),
            ("Need-to-know access", "Only those who need the material see it, and only with your approval."),
            ("A sensitivity review before every release", "What stakeholders say in private stays out of the material that is delivered."),
            ("What you send through this website", "It is kept in private storage and used only to prepare your engagement plan. The website’s copy of the file is deleted after 90 days."),
        ],
    },

    # ------------------------------------------------------------------ 09 questions
    "faq": {
        "eyebrow": "Questions before you start",
        "title": "The decision is yours, an error can be traced, and the price is fixed",
        "items": [
            ("What happens when the AI is wrong?", "Every claim is tied to a graded source, so an error can be traced and corrected. What is said in meetings counts as a position, not a fact, until another source confirms it. And you see drafts before anything is final."),
            ("Does it work in Arabic?", "Yes. Arabic is the default: correspondence and documents in formal Arabic, and meetings in Arabic. English can be chosen when you send the scope of work."),
            ("Will it replace civil servants?", "No. Horus does the analytical work that is usually commissioned from outside. Officials set the direction, give their views and take every decision."),
            ("How is it different from AI chat tools?", "Those are tools that answer the person using them. Horus runs a whole engagement to a method: checkpoints, an evidence register and quality reviews before every release."),
            ("Who owns the outputs and the decision?", "The institution owns the decision and the outputs. Horus is accountable for the quality of its work."),
            ("What does it cost?", "A fixed price per scope of work, agreed before the start."),
        ],
    },

    # ------------------------------------------------------------------ 10 start: the two forms
    "send": {
        "eyebrow": "Start",
        "title": "Send a scope of work",
        "lead": "Attach the document as your institution wrote it, or paste its text. Horus reads the whole scope and replies within one working day with its reading of the problem, its questions and a proposed plan for the engagement.",
        "next_label": "What happens after you send it",
        "next": ["You receive a request number at once.", "Within one working day: Horus’s reading of the scope, its questions and the engagement plan.", "You confirm the brief, and the engagement starts."],
    },
    "request": {
        "title": "Or request a demo",
        "lead": "Leave your details and we will be in touch to schedule a call in which we present Horus and show a demo of how it works.",
        "note": "Two proposed times within one working day.",
    },
    "form": {
        "file": "Scope-of-work document",
        "file_cta": "Choose the file or drop it here",
        "file_help": "PDF, Word or a text file, up to 15 MB.",
        "file_remove": "Remove the file",
        "text": "Or paste the text here",
        "text_ph": "The decision required, the questions, the stakeholders, the deliverables and the dates, as the scope states them.",
        "organisation": "Organisation",
        "organisation_ph": "Ministry, authority or agency",
        "country": "Country",
        "name": "Name and role",
        "name_ph": "Name, position",
        "email": "Work email",
        "phone": "Contact number",
        "phone_ph": "With the country code",
        "language": "Engagement language",
        "language_ar": "Arabic",
        "language_en": "English",
        "language_default": "default",
        "language_help": "The whole engagement runs in the language you choose: correspondence, documents and meetings. English is selected because you are reading the English site; Arabic, Horus’s default, is one click away.",
        "honeypot": "Leave this field empty",
        "submit_send": "Send the scope of work",
        "submit_demo": "Request the demo",
        "note_send": "The scope is kept in private storage and used only to prepare your engagement plan.",
        "note_demo": "Your details are used to arrange the demo, and for nothing else.",
        "noscript": "This form needs JavaScript. You can also email your scope of work to horus@horushq.ai.",
        "required": "required",
    },
    # messages read by site.js (kept as plain text: no HTML)
    "msg": {
        "sending": "Sending…",
        "ok_send": "Received. Horus is reading the scope and will reply within one working day.",
        "ok_demo": "Received. Within one working day we will be in touch to schedule the call and the demo.",
        "ref": "Request number:",
        "name": "Your name and role are required.",
        "organisation": "The organisation’s name is required.",
        "country": "The country is required.",
        "email": "A valid work email is required.",
        "phone": "A contact number is required.",
        "scope": "Attach the scope-of-work document or paste its text.",
        "language": "Engagement language: Arabic or English.",
        "file_too_large": "The file is larger than 15 MB. Attach a smaller file, or send the request without it and email the document to horus@horushq.ai.",
        "file_type": "That file type is not accepted. Accepted: PDF, Word or a text file.",
        "rate_limited": "Too many requests have come from this connection. Try again in an hour, or write to horus@horushq.ai.",
        "unavailable": "The request could not be sent just now. Try again in a minute, or write to horus@horushq.ai.",
        "network": "No connection. Check the network and try again.",
        "fix": "Please complete the following:",
        "file_chosen": "Attached file:",
    },

    # ------------------------------------------------------------------ footer and small pages
    "footer": {
        "line": "An AI agent for government decision-making.",
        "contact_label": "Contact",
        "pages_label": "On this site",
        "privacy": "No cookies, no trackers and no requests to third parties.",
        "rights": "© 2026 Horus",
        "top": "Back to top",
    },
    "notfound": {
        "title": "Page not found",
        "p": "The address you asked for does not exist on this site.",
        "home": "Back to the home page",
    },
}
