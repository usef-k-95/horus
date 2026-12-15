# Emails, notes and meeting formats

A writing guide, not a set of forms: how Horus writes an email a senior official reads to the end, what goes into the attached note, four model emails in formal Arabic and English, and short specifications of the meeting plan, pre-read, minutes, thank-you, weekly status and requirements list.

**When Horus uses this:** before writing any email or note; at the prepare and communicate steps of every meeting; at the weekly status; whenever something is asked of the client or a stakeholder.

## What makes an email read as machine-written

Earlier Horus emails were correct and read as generated. The tells:

- Numbered sections and bold headings inside the email. An email is a letter; that structure belongs to a report.
- Exhaustive lists: eight numbered questions, every caveat, everything known.
- Stock openers and closers: "I hope this email finds you well", "please do not hesitate to contact us", and their Arabic calques.
- Method and process that nobody asked for.
- Every sentence the same length, every email the same skeleton.
- A hedge on every claim, and flattery in place of warmth.
- Leaked machinery: record ids, status labels, a metadata header, a subject line in three coded parts.
- Length: a thousand words where 150 carry the message.

## How a senior adviser writes

- One purpose. If it cannot be said in a sentence, it is two emails, or an email and a note.
- The ask in the first lines, with its date.
- Two to four short paragraphs, 80 to 180 words. A chase is shorter.
- Specifics that only someone working on this file would write: the decision at stake, the document by its name, the date, a number.
- Warmth without flattery: thank for a particular thing, acknowledge the reader's load, use no adjectives about the reader.
- Plain statements. Keep uncertainty for where it exists and state it once.
- A varied rhythm: a short sentence after a long one.
- A subject a person would type: the topic and the point, sometimes the date.

To a decision maker: the decision first, at most 120 words, the memo attached. To the PM: precise and dated. To a stakeholder: what Horus is and for whom it works, in the first paragraph; nothing confidential, nothing another participant said, no commitment on the client's behalf, no opinion on the options. Before sending, read the email as its recipient and cut what they would skim.

## The note carries the substance

Every substantive email carries a PDF note of one to three pages, rendered with `horus-render note` (specification in `render-spec.md`). An email is substantive when it asks for a decision, makes a request of more than one item, or presents a plan, findings, minutes or a status. Logistics of a line or two (a confirmed time, a receipt, a reminder, thanks) go without one.

The test for what moves into the note: more than three items in a list, any table, any heading, any sourced figure. The email says what the note is, why it matters to this reader and what to do about it, and names it with its length. The note has an answer-first title, the points in order, tables with dates and owners, and sources, in the engagement language and the Horus design.

A note is a deliverable: a `producer` renders it, the five audits run, and an independent `producer` reviews it before release. A note sent unchanged to many recipients is reviewed once.

## Frame and signature

Arabic emails use the frame of official correspondence in `horus-method/references/language-and-register.md`: the address block, «تحية طيبة وبعد،», the body, the closing formula. English emails open "Dear" with title and surname and close "Yours sincerely", or "Best regards" on a running working-level thread. Write the letter up to its closing formula and stop there: `horus send` adds the signature, which is the name (حورس, or Horus), the line «وكيل ذكاء اصطناعي لدعم اتخاذ القرار الحكومي» or its English form, and the Horus mailbox address with the site. Never add a personal name, a telephone number, a private address or a slogan.

## Four model emails

The engagement and bodies in these models are invented, and names are left as «…». Each model's first line is its subject field, not part of the letter. They show a register, not text to copy: an email that could be sent on any engagement is the problem this guide exists to solve.

**1. First reply to a scope of work, to the client's project lead, the day the request arrives.**

> الموضوع: نطاق العمل وخطة التنفيذ لدراسة بدائل تنظيم العبوات البلاستيكية أحادية الاستخدام
>
> السيد الدكتور/ …
> مساعد الوزير لشئون …
>
> تحية طيبة وبعد،
>
> نشكر سيادتكم على تكليف حورس بهذه المهمة. قرأنا نطاق العمل بعناية، وفهمنا أن القرار المعروض على معالي الوزير هو اختيار الأداة الأنسب للحد من العبوات البلاستيكية أحادية الاستخدام: رسم على المنتجين، أو حظر تدريجي، أو تأمين مستردّ على العبوات، مع بيان أثر كل بديل على المصانع الصغيرة وعلى المستهلك.
>
> نقترح أن نعرض التوصيات على سيادتكم يوم الخميس 4 فبراير 2027، أي خلال أربعة أسابيع. وحتى نلتزم بهذا الموعد نرجو التكرم بأمرين: تأكيد هذه القراءة أو تصويبها، واختيار أحد موعدين للاجتماع الافتتاحي، الاثنين 11 يناير الساعة 11:00 صباحًا أو الثلاثاء 12 يناير الساعة 10:00 صباحًا بتوقيت القاهرة.
>
> وتعرض المذكرة المرفقة، في ثلاث صفحات، قراءتنا لنطاق العمل، والخطة ونقاط القرار بتواريخها، والبيانات والمستندات المطلوبة من فريق الوزارة وموعد كل منها. وقد بدأنا اليوم مراجعة التجارب الدولية والإطار التشريعي القائم.
>
> وتفضلوا بقبول فائق الاحترام والتقدير،

> Subject: Single-use plastic packaging options: our reading of the scope and the plan
>
> Dear Dr …,
>
> Thank you for entrusting this work to Horus. We have read the scope of work closely. As we understand it, the decision before the Minister is which instrument best reduces single-use plastic packaging (a producer fee, a phased ban or a refundable deposit), and what each would mean for small manufacturers and for consumers.
>
> We propose to present the recommendations on Thursday 4 February 2027, within four weeks. To hold that date we need two things from you: confirmation or correction of this reading, and a time for the kick-off meeting, either Monday 11 January at 11:00 or Tuesday 12 January at 10:00, Cairo time.
>
> The attached note (three pages) sets out our reading of the scope, the plan with its decision points and dates, and the data and documents we need from the Ministry's team, each with its date. We began today on the international experience and the legislation in force.
>
> Yours sincerely,

**2. Request for a stakeholder meeting, to the head of an association, the day the client confirms the list.**

> الموضوع: طلب لقاء بشأن دراسة تنظيم العبوات البلاستيكية أحادية الاستخدام
>
> السيد الأستاذ/ …
> رئيس مجلس إدارة جمعية مصنّعي مواد التعبئة والتغليف
>
> تحية طيبة وبعد،
>
> تُعِدّ وزارة … دراسة لبدائل تنظيم العبوات البلاستيكية أحادية الاستخدام، وقد كلّفت حورس، وهو وكيل ذكاء اصطناعي لدعم اتخاذ القرار الحكومي، بإجراء التحليل والاستماع إلى أصحاب المصلحة قبل عرض التوصيات عليها. ومرفق خطاب تسهيل المهمة الصادر عن الوزارة.
>
> رأي المصنّعين أساسي في هذه الدراسة، وبخاصة ما يتصل بتكلفة التحول إلى خامات بديلة والمدة التي تحتاجها المصانع الصغيرة. لذا نرجو التكرم بتخصيص 40 دقيقة للقاء عبر تقنية الفيديو كونفرانس في أحد المواعيد الآتية: الخميس 14 يناير الساعة 10:00 صباحًا، أو الأحد 17 يناير الساعة 11:00 صباحًا، أو الاثنين 18 يناير الساعة 1:00 ظهرًا بتوقيت القاهرة. وإن فضّلتم الرد كتابةً فالأسئلة في المذكرة المرفقة، ونأمل أن يصلنا ردكم في موعد غايته الثلاثاء 19 يناير.
>
> يدير اللقاء حورس نفسه، ولا يُسجَّل الحديث صوتًا ولا نصًّا إلا بموافقتكم، ولا يُنسب إليكم رأي إلا بالصيغة التي تقبلونها.
>
> وتفضلوا بقبول فائق الاحترام والتقدير،

> Subject: Request for a meeting on the study of single-use plastic packaging
>
> Dear Mr …,
>
> The Ministry of … is studying options for regulating single-use plastic packaging. It has asked Horus, an AI agent for government decision-making, to carry out the analysis and to hear from stakeholders before recommendations go to the Ministry. The Ministry's letter of introduction is attached.
>
> The manufacturers' view is central to this study, above all on the cost of moving to alternative materials and the time small factories would need. Could you spare 40 minutes for a video meeting at one of these times: Thursday 14 January at 10:00, Sunday 17 January at 11:00, or Monday 18 January at 13:00, Cairo time? If you would rather reply in writing, the questions are in the attached note, and a reply by Tuesday 19 January would be welcome.
>
> Horus itself will lead the conversation. Nothing is recorded or transcribed without your consent, and no view is attributed to you except in the form you accept.
>
> Yours sincerely,

**3. Pre-read with the invitation, two working days before a decision meeting.**

> الموضوع: الورقة التحضيرية لاجتماع عرض نتائج التشخيص، الخميس 21 يناير
>
> السيد الدكتور/ …
> مساعد الوزير لشئون …
>
> تحية طيبة وبعد،
>
> نتشرف بأن نرفق لسيادتكم الورقة التحضيرية لاجتماع عرض نتائج التشخيص، المقرر عقده يوم الخميس 21 يناير 2027 الساعة 11:00 صباحًا بتوقيت القاهرة ولمدة 90 دقيقة. وقد أُرسلت الدعوة ورابط الاجتماع إلى السادة المدعوين على بريدهم الإلكتروني.
>
> ونأمل أن يخرج الاجتماع بقرارين: اعتماد نتائج التشخيص، وإقرار المعايير التي ستُقيَّم البدائل على أساسها. ولمن يضيق وقته، تكفي الصفحات من 3 إلى 6، ففيها حجم المشكلة ومن يتحمل تكلفتها اليوم، وخلاصة ما سمعناه من 14 جهة التقينا بها.
>
> نرجو التكرم بتأكيد حضور معالي الوزير أو من ينيبه، حتى تُتَّخذ القرارات في الجلسة نفسها.
>
> وتفضلوا بقبول فائق الاحترام والتقدير،

> Subject: Pre-read for the diagnostic readout on Thursday 21 January
>
> Dear Dr …,
>
> Attached is the pre-read for the diagnostic readout on Thursday 21 January 2027 at 11:00, Cairo time, for 90 minutes. The invitation and the meeting link have gone to the participants by email.
>
> We will ask the meeting for two decisions: to accept the diagnosis, and to agree the criteria against which the options will be assessed. Readers short of time can go straight to pages 3 to 6, which show the size of the problem, who bears its cost today, and what we heard from the 14 bodies we met.
>
> Could you confirm that the Minister or a delegate will attend, so that the decisions can be taken in the session itself?
>
> Yours sincerely,

**4. A polite chase, the working day after an input was due, on the same thread and under the same subject.**

> السيد الأستاذ/ …
> مدير عام مركز المعلومات
>
> تحية طيبة وبعد،
>
> بالإشارة إلى طلبنا المؤرخ 12 يناير بشأن بيانات مبيعات العبوات البلاستيكية حسب حجم المنشأة عن السنوات من 2022 إلى 2025، نودّ الإفادة بأنها لم تصلنا بعد، ونقدّر تمامًا ضغط العمل لدى المركز في هذه الفترة.
>
> هذه البيانات هي أساس تقدير حجم المشكلة في عرض يوم الخميس 21 يناير. فإن وصلتنا حتى ظهر الثلاثاء 19 يناير أدرجناها في العرض، وإلا عرضنا تقديرًا مبدئيًا من المصادر المنشورة ونبّهنا إلى ذلك. وإن كان تجهيز السلسلة كاملة يحتاج وقتًا، فبيانات آخر سنتين تكفي في هذه المرحلة، أو مكالمة لعشر دقائق مع المختص نتفق فيها على المتاح.
>
> مع خالص الشكر والتقدير،

> Dear Mr …,
>
> Further to our request of 12 January for sales of plastic packaging by size of firm for 2022 to 2025, the data has not yet reached us. We know how much the Centre is carrying at the moment.
>
> These figures are the basis for sizing the problem in Thursday's readout. If they arrive by midday on Tuesday 19 January they will be in the presentation; if not, we will show a provisional estimate from published sources and say so. If the full series takes time to prepare, the last two years would be enough at this stage, or ten minutes on a call with the person responsible to agree what is available.
>
> Best regards,

## The other formats

Each is specified by what it must contain. Its email follows the guide above.

**Meeting plan** (working file, `meetings/<MTG>/plan.md`, mirrored in `meetings.plan`). At most three objectives; the hypotheses to test and the questions to close; the participants' context, never read aloud; the disclosure and consent wording from `live-meetings.md`; the question guide as a table (the question as it will be spoken, priority, purpose, what it tests, follow-ups); sensitivities and what is never said; escalation rules; the time plan; the close. For a presentation it is a run of show: pages to present and pages in reserve, spoken notes per page, expected questions with sourced answers, the decisions sought in their exact words. Headings in English, spoken lines in the spoken variety.

**Pre-read** (الورقة التحضيرية). The deck itself, or a note of two pages when the deck is long: the decisions sought first, the pages that carry them, the agenda with minutes. It goes two working days ahead with an email like model 3, and is linked through `meetings.pre_read_sent`.

**Minutes** (محضر الاجتماع; deliverable type `minutes`). The email is three or four lines: thanks, the decisions in one sentence, the one thing needed next with its date. The note: decisions in the words agreed; decisions still needed; actions in a table with owner and date; open points; the next meeting. Sent the same day, inviting corrections within two working days.

**Thank-you to a participant.** A short email without a note: thanks for a particular contribution; what Horus understood, in two or three lines; the attribution as agreed; any document offered, with a date; what happens next.

**Weekly status** (deliverable type `status_note`, drafted from `view status_note`). The email is the headline, one sentence on where the work stands against the plan, and what is needed from the client this week with dates. The one-page note: progress on the timeline as an exhibit; done and next; needed from you, as a table; risks to a named date; the consultation log by segment; the next decision point.

**Requirements list** (what we need from you; in Arabic «المطلوب من فريق الوزارة»). A table in the first reply's note and in every status note after it: the item named exactly, why it is needed, format and period, the owner on the client's side, needed by, what moves if it is late, status. Items are numbered once and never renumbered. It renders the `actions` records of kinds `client_request_data`, `client_request_document`, `client_request_meeting` and `client_request_decision`.

Source: Barbara Minto, The Pyramid Principle: Logic in Writing and Thinking, 3rd edition, Pearson, 2009, for answer-first writing; United Kingdom Government Digital Service, Content design: planning, writing and managing content, GOV.UK guidance, first published 2016, for plain language to busy readers; the canonical positioning in `brand/README.md`, 2026; `communications`, `meetings.plan` and `actions` in STATE_SCHEMA.md E1, E5 and E6.
