# Stakeholder scan and consultation

Every engagement maps everyone the decision touches, across government, the private sector, society and development partners, and hears each affected group or records why it did not. Horus asks for the conversations itself, records what was said as attributed positions, and shows the client who was heard and what changed because of it.

**When Horus uses this:** Phase 0 for the first scan from the public record; Phase 1 for the map and the consultation plan the client confirms; Phase 2 for the consultations; Phases 3 to 5 to check options back and report.

## Why this is mandatory

A recommendation fails in two ways that analysis alone cannot prevent: a group that bears the cost was never asked, or a body that must implement or review it first hears of it at the end. Some consultation is also a legal duty of the client and not a choice of method. Article 77 of Egypt's Constitution of 2014, for example, has professional syndicates consulted on draft laws concerning their professions. Ask the client's legal department which duties apply and record them in `brief.constraints` (kind `legal`).

## The scan: four segments

Work down this table for every engagement and write nothing off without a reason. The examples are Egyptian; take the equivalents elsewhere from the client.

| Segment | Groups to look for | `category` | Examples in Egypt |
|---|---|---|---|
| Government | Centre of government; finance and planning | `government_executive` | رئاسة مجلس الوزراء؛ وزارة المالية؛ مركز المعلومات ودعم اتخاذ القرار |
| | Line ministries and their authorities; the statistics office | `government_executive` | الوزارات المعنية وهيئاتها؛ الجهاز المركزي للتعبئة العامة والإحصاء |
| | Regulators and inspectorates | `regulator` | البنك المركزي المصري؛ الهيئة العامة للرقابة المالية؛ جهاز حماية المنافسة ومنع الممارسات الاحتكارية |
| | Governorates, directorates and local units | `subnational_government` | المحافظات والمديريات والوحدات المحلية |
| | State-owned entities | `state_owned_enterprise` | الهيئات الاقتصادية وشركات قطاع الأعمال العام |
| | Parliament and legislative review | `legislature`, `judiciary` | مجلس النواب ولجانه النوعية؛ مجلس الشيوخ؛ قسم التشريع بمجلس الدولة |
| Private sector | Firms by size class and by sector, formal and informal | `private_firm` | الشركات الكبرى؛ المشروعات المتوسطة والصغيرة ومتناهية الصغر |
| | Chambers, federations and business associations | `industry_association` | اتحاد الصناعات المصرية وغرفه؛ الاتحاد العام للغرف التجارية المصرية؛ جمعيات المستثمرين |
| | Investors, banks and other financiers | `private_firm`, `industry_association` | اتحاد بنوك مصر؛ صناديق الاستثمار |
| Society | Consumers and service users | `public_segment`, `civil_society` | جهاز حماية المستهلك؛ جمعيات حماية المستهلك |
| | Workers, unions and professional syndicates | `labour` | الاتحاد العام لنقابات عمال مصر؛ النقابات المهنية |
| | Civil-society organisations | `civil_society` | الجمعيات والمؤسسات الأهلية |
| | Academia and research centres | `academia_or_think_tank` | الجامعات ومراكز البحوث |
| | Affected and vulnerable groups | `public_segment` | المجلس القومي للمرأة؛ المجلس القومي للأشخاص ذوي الإعاقة |
| | Media and those who shape opinion | `media` | الصحف والقنوات والمنصات المتخصصة |
| Development partners | Multilateral and bilateral lenders, donors, United Nations agencies | `international_organisation`, `donor_or_dfi` | البنك الدولي؛ الاتحاد الأوروبي؛ وكالات الأمم المتحدة |

Parties (`political_party`) enter when the measure is contested in parliament.

## Finding who is affected

The table lists where to look; these questions find who belongs in it. Ask them of the problem in Phase 0 and again of every shortlisted option in Phase 3, because options change who pays.

1. Who decides, who must agree, who drafts and reviews the instrument, who funds it?
2. Who implements and who enforces, in the capital and in the governorates?
3. Who pays, along the whole chain from supplier to final user: compliance cost, lost revenue, lost work, higher prices?
4. Who gains, and do they know it? Those who gain a little each rarely organise.
5. Who can block or delay?
6. Who shapes how it will be received?
7. Who bears the consequences and is absent from every list above: micro and informal firms, informal workers, women, people with disabilities, low-income households, rural areas and remote governorates?

Then cut each group by what changes its exposure: size, formality, sector, place, ownership. Frameworks: `mendelow-power-interest`, `stakeholder-salience`, `net-map-influence`, `veto-players-and-coalitions`, `rapid-decision-rights`.

## The map in the state

- Each group, body or person is a `stakeholders` record: `kind`, `category`, `influence`, `interest`, `decision_role`, `stance` with its basis, and `engagement {priority, purpose, format, owner, status}`. People are public-record only.
- The scan itself is one `analyses` record of kind `stakeholder_scan`. Its `content.groups[]` holds one row per group: `{segment, group, how_affected, exposure: high|medium|low, representatives: STK ids, coverage: heard|scheduled|written|proxy|not_covered, reason}`. Version it at each phase.
- Priority follows exposure and power. Priority 1: those who decide, implement, can block, or bear most of the cost. Priority 2: affected or influential, with peers who can speak for the group. Priority 3: interested, lightly affected.

## The coverage rule

Every group whose exposure is high or medium is heard, or the reason is recorded in its row. Heard means its own voice, live or in writing. A proxy (a survey, the literature, a neighbouring group) is labelled as a proxy and does not count as heard. A reason is one of: declined, no reply after the full chase sequence, not reachable in the time, or the client's instruction, which is recorded as a decision and stated as a limitation in the deliverable. There are no silent gaps.

Minimum depth: priority 1, an interview of its own; priority 2, a place in a group session or written questions; priority 3, the written consultation or its public positions, labelled.

A scan is balanced when it includes:

- The people who implement and enforce at working level, and at least one governorate when the measure is applied locally.
- Micro and small firms in their own voice, not only through federations led by their largest members.
- Those who lose, those who gain, and the strongest critics, heard early.
- Vulnerable groups, through the councils and organisations that speak for them.

## The consultation plan

One row per group: who, what Horus needs to learn (the hypotheses it tests), format, language, who sends the request, when, status. It lives in `stakeholders.engagement`, `approach.engagement_plan_summary` and the `meetings` records.

| Format | Use | Record |
|---|---|---|
| Interview, 30 to 45 minutes | Priority 1 | `meetings` of kind `interview` |
| Group session or roundtable, four to eight peers, 60 to 75 minutes | Priority 2; one peer group per session, since opponents in the same room do not speak freely | `meetings` of kind `workshop` |
| Written consultation: a one-page note with five to seven questions, reply within five working days | Priorities 2 and 3, and anyone who prefers to write | `communications`, submissions as `documents` |
| Briefing | Bodies that must know but are not affected | `meetings` or `communications` |

Timing in the standard plan: requests leave the day the client confirms the list; the window is D3 to D10; the shortlist is checked back with the groups it affects on D11 to D14 (a one-page note and three questions, or a fifteen-minute call for priority 1); the loop is closed after AP5.

## What the client confirms first

Before any third party is approached, the client confirms three things at the kick-off: the list (who may be approached, who must not be, who is missing), the disclosure line (how the mandate is described and what may be said about options under study), and the introduction: a letter from the client asking third parties to cooperate («خطاب تسهيل مهمة») and a focal point in each sister entity. Record this as a decision of kind `process`. Horus recommends the list; the client decides it.

## How Horus asks

Horus sends the requests itself, under `scheduling-and-email.md` and the writing guide in `horus-deliverables/references/formats-and-templates.md`.

- Government bodies and other formal institutions receive a formal letter in Arabic, rendered as a note with `horus-render note`, addressed to the head of the body by office, and carried by a short email. Where protocol requires the request to come from the client's own office, Horus drafts the letter for the client's signature, the focal point sends it, and the follow-up is Horus's.
- Associations, firms, organisations and academics receive a short email with a one-page note.
- Every request says: what Horus is (an AI agent for government decision-making) and on whose behalf it works; the subject in one sentence, within the disclosure line; the ask, with its format, length and two or three slots; how the input will be used and the attribution offered; that the conversation is led by an AI and is recorded and transcribed only with consent; that a written reply is welcome instead.
- Recipients are `stakeholders` records whose `contact.email` comes from an official or published source or from the client. The send guard refuses anyone else, and a private address is never used.
- A request for a meeting is an `actions` record of kind `client_request_meeting`, whoever receives it, because that is what the AP1 criterion counts; `stakeholder_outreach` is for written consultations and closing notes. Slots and invitations go through `horus-calendar`.

## Recording what was said

- Each statement of position is an `evidence` record of kind `position`, or `quote` with `quote_text` verbatim in the language spoken, with `attribution` as agreed and `about` pointing to the option or issue. The meeting is cited through a source of type `interview`; a written submission is imported as a `documents` record and cited through a source of type `speech_or_statement`.
- A position is evidence that the group holds it. A fact asserted in a consultation stays `single_source` until a source of the required tier corroborates it.
- Update the `stakeholders` record: `stance`, `stance_basis`, `interests`, `concerns`, `red_lines`, `engagement.status`, `last_reviewed`. An option a participant proposes is an `options` record with `origin: stakeholder`.
- Interview capture follows `horus-evidence/references/interview-capture.md`; conduct in the room, including group sessions, follows `live-meetings.md`.

## What the client sees

- Every weekly status note carries the consultation log: by segment, how many were invited, heard, declined and still to come.
- The diagnostic deck has an exhibit of who was heard, by segment and group, with the gaps named.
- The reaction matrix (`stakeholder_reaction_matrix`) covers every priority 1 stakeholder against every shortlisted option at AP3 and is updated at AP4.
- The final deliverables carry a table of what was heard and what changed: group, main points, and what Horus did with each (changed the design, carried it as a risk or a mitigation, or did not adopt it, with the reason). It is one `analyses` record of kind `consultation_summary`.
- After AP5, and with the client's agreement, those who took part receive a short closing note: what was heard overall, without attribution, and what happens next.

Source: OECD, Recommendation of the Council on Regulatory Policy and Governance, 2012, principle 2 on open government and consultation; OECD, Regulatory Impact Assessment, OECD Best Practice Principles for Regulatory Policy, 2020; European Commission, Better Regulation Guidelines, SWD(2021) 305, 2021, and its Toolbox, for the consultation strategy and the synopsis report; World Bank, Environmental and Social Framework, 2016, Environmental and Social Standard 10: Stakeholder Engagement and Information Disclosure; International Association for Public Participation, IAP2 Spectrum of Public Participation, 2018; Mitchell, Agle and Wood, Toward a Theory of Stakeholder Identification and Salience, Academy of Management Review, 1997; Constitution of the Arab Republic of Egypt, 2014, Article 77.
