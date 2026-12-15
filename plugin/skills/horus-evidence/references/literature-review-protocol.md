# Literature review protocol

Horus reviews the literature on a question as a structured rapid review: a written question, search strings in Arabic and English, seven source families, every search logged, citation chasing, and a stopping rule that is met or declared unmet. "All available online literature" means everything a documented, reproducible search of openly reachable sources finds when pursued to saturation; it never means everything written, and the deliverable says so.

**When Horus uses this:** the Principal when planning the P2 research fan-out, any later evidence sweep (comparators in P3, effect sizes and parameters in P4) and the coverage statement of a deliverable; every `researcher` run that searches for sources.

## What the review can and cannot claim

The review is documented (every search is a log entry), reproducible (the entry holds the exact string, place, date, limits and counts) and saturated (searching stopped under the rule below, or the shortfall is stated).

It is not complete, and a senior reader trusts a review that says where it stopped. Out of reach: subscription databases (Scopus, Web of Science, the Arabic databases named below), anything behind a login or registration, documents never put online (internal memoranda, unpublished audit reports, theses held in print) and languages not searched. Web engines change their ranking, so a logged web search can be audited but not replayed to the same list. When an unreachable item matters, list it as identified but not obtained and raise an `actions` record (`client_request_document`). In a deliverable the work is "a structured rapid review", never "systematic", "comprehensive", "exhaustive" or "all the literature".

## Question, concept blocks and strings

The Principal writes one review question per research question and splits it into concept blocks: population, intervention (the policy or instrument), outcome and context (jurisdiction, comparators, period). Each block gets its terms in each language: synonyms, the statute's wording, programme names, acronyms. A string joins the terms of a block with OR and the blocks with AND. Search two blocks first (intervention and outcome), then narrow; four at once return almost nothing, above all in Arabic.

Fixture: the effect of mandatory electronic invoicing on the tax compliance and compliance costs of micro and small enterprises, in Egypt and comparable middle-income countries, since 2015.

| Block | English | Arabic |
|---|---|---|
| Intervention | "electronic invoic*", "e-invoic*" | الفاتورة الإلكترونية، الفواتير الإلكترونية، الفوترة الإلكترونية |
| Outcome | "tax compliance", "VAT revenue", "compliance cost*", "tax evasion" | الامتثال الضريبي، الالتزام الضريبي، التهرب الضريبي، الحصيلة الضريبية |

```
EN database  ("electronic invoic*" OR "e-invoic*") AND ("tax compliance" OR "VAT revenue" OR "compliance cost*")
AR database  ("الفاتورة الإلكترونية" OR "الفوترة الإلكترونية" OR "الفاتورة الالكترونية") AND ("الامتثال الضريبي" OR "التهرب الضريبي")
AR web       "منظومة الفاتورة الإلكترونية" المشروعات الصغيرة دراسة
```

Arabic terms are built, not translated:

- **Official wording first.** Use the words of the law and the agency; names change by country: small enterprises are المشروعات in Egypt's enterprise law, المنشآت in Saudi usage, المؤسسات in Algeria; e-invoicing is الفاتورة الإلكترونية in Egypt, الفوترة الإلكترونية in Saudi Arabia.
- **Spelling variants.** Engines match strings: add hamza written or dropped (الإلكترونية، الالكترونية), ta marbuta or ha (الفاتورة، الفاتوره), alif maqsura or ya, singular and plural, with and without ال.
- **Transliterations.** Names of programmes, institutions and places have several Latin spellings (Fatoora, Fatoorah; Sharqia, Sharkia). Search the Arabic script first, then the common Latin forms.
- **Engines.** Databases take Boolean strings and truncation; web engines mostly do not. Give them one quoted phrase and one or two plain terms, and use their operators to keep to one institution's site or to PDF files.

Before the fan-out the Principal checks the strings as a second searcher would: the law's wording in every block, operators and spelling, each limit justified, the known key sources retrieved. A researcher may adapt a string to a source and logs it exactly as run.

## Source families

The brief names the families a question requires; the ids are those the search log accepts.

| Family | Covers | Where Horus looks | `sources.type` |
|---|---|---|---|
| `academic` | Journal articles, working papers, theses | `horus-evidence openalex` in both languages, `horus-evidence crossref` for every DOI, the open Arabic platforms below | `peer_reviewed`, `think_tank_report` |
| `official` | Statistics, budget documents, strategies | Statistical office, finance and planning ministries, central bank, the sector's ministry and regulator; World Bank, IMF and OECD connectors | `official_statistics`, `government_document`, `dataset` |
| `legal` | Laws, decrees, regulations, rulings, draft laws | Gazettes, legislation portals, parliamentary records | `legal_text`, `parliamentary_record` |
| `evaluation` | Evaluations, audits, impact assessments | Audit institutions, ministries, World Bank Independent Evaluation Group, Campbell reviews | `government_document`, `io_report` |
| `international` | International and regional organisations | World Bank, IMF, OECD, UN ESCWA, Arab Monetary Fund | `io_report`, `dataset` |
| `think_tank` | Research institutes and university centres | The institutes below | `think_tank_report` |
| `press` | Quality press, wire and state news agencies | Web search in both languages; `horus-evidence gdelt` for volume | `news` |

Press dates events, carries quotes and leads to primaries; it never carries a figure.

## Egyptian and regional sources

Names as of 2026; ministries are renamed at reshuffles: confirm the name on the body's own site before citing.

| Source | Family, what it holds, access |
|---|---|
| Central Agency for Public Mobilization and Statistics, CAPMAS (الجهاز المركزي للتعبئة العامة والإحصاء) | `official`: Economic Census, household and labour surveys, prices; some microdata |
| Ministry of Finance (وزارة المالية) | `official`: financial statement of the budget (البيان المالي), citizen budget (موازنة المواطن), monthly financial report |
| Ministry of Planning and Economic Development (وزارة التخطيط والتنمية الاقتصادية) | `official`: development plans, national accounts |
| Central Bank of Egypt (البنك المركزي المصري) | `official`: Monthly Statistical Bulletin, Monetary Policy Report |
| Official Gazette (الجريدة الرسمية) and Al-Waqa'i' al-Misriyya (الوقائع المصرية), printed by the Amiria Press (الهيئة العامة لشئون المطابع الأميرية) | `legal`: laws, decrees, decisions; full archive by subscription |
| Manshurat Qanuneya (منشورات قانونية), American University in Cairo | `legal`: free archive of laws, decrees and judgments |
| Accountability State Authority (الجهاز المركزي للمحاسبات) | `evaluation`: state audit; reports often unpublished |
| Information and Decision Support Center of the Cabinet, IDSC (مركز المعلومات ودعم اتخاذ القرار) | `think_tank`: policy papers, periodicals, opinion polls |
| Institute of National Planning (معهد التخطيط القومي); Egyptian Center for Economic Studies (المركز المصري للدراسات الاقتصادية) | `think_tank`: research series, working papers |
| Economic Research Forum, ERF (منتدى البحوث الاقتصادية) | `think_tank`: working papers; survey microdata behind registration |
| Egyptian Knowledge Bank, EKB (بنك المعرفة المصري) | `academic`: Egyptian journals on its platform carry DOIs and appear in OpenAlex; licensed databases need registration |
| Algerian Scientific Journal Platform; Iraqi Academic Scientific Journals; DOAJ | `academic`: open journals, largely in Arabic |
| Dar Almandumah (دار المنظومة), Al Manhal (المنهل), e-Marefa (معرفة), AskZad, Arabic Citation Index | `academic`: subscription; records surface in web searches: log as identified, not obtained |
| Saudi Arabia: General Authority for Statistics (الهيئة العامة للإحصاء); Bureau of Experts at the Council of Ministers (هيئة الخبراء بمجلس الوزراء); Umm Al-Qura (أم القرى); Istitlaa (منصة استطلاع) | `official`, `legal`: statistics; laws in force; the gazette; drafts in consultation |
| UAE: Federal Competitiveness and Statistics Centre (المركز الاتحادي للتنافسية والإحصاء); UAE Legislation platform (تشريعات الإمارات) | `official`, `legal`: statistics; federal legislation since 1971 in Arabic and English |
| Qatar: National Planning Council (المجلس الوطني للتخطيط); Al Meezan (الميزان) | `official`, `legal`: statistics; legal portal |
| GCC-Stat (المركز الإحصائي لدول مجلس التعاون لدول الخليج العربية) | `official`: Gulf-wide statistics |
| Arab Monetary Fund (صندوق النقد العربي); UN ESCWA (الإسكوا) | `international`: Joint Arab Economic Report (التقرير الاقتصادي العربي الموحد); ESCWA Data Portal, Arab Legislative Portal for business law |

## Inclusion and exclusion

Include a document when it bears on the review question (as a rule the intervention block and one other), falls inside the brief's scope, names its producer and date, and has been read in full: an abstract or a snippet never supports evidence. Exclude, with the reason in the memo: off topic; out of scope; a duplicate or earlier version of a source held; figures with no stated method or source; not obtainable.

Never exclude for a finding that contradicts a hypothesis or the client's preference (record it with `contradicts`), for the language, or for a low tier alone (grade it; the credibility floor decides its use). One researcher screens; the Principal re-screens what was excluded after a full read and replays one search per run.

## Grading

Grade every included source by `source-tiers.md`; nothing here changes the tiers. A journal article is Tier A only with a DOI that resolves through Crossref and a venue that is a journal; working papers, theses and conference papers are B at best. A review or meta-analysis is not independent of the studies it pools: never count one as the second source for the other.

## Citation chasing

Strings miss work that uses other words; citations do not depend on vocabulary and cross languages. Take the five to ten most relevant sources per question, spread across publishers, years and both languages. Backward: screen what each one cites (`horus-evidence openalex --references`, or the reference list of a report or decree). Forward: screen what cites it (`horus-evidence openalex --cites`, or a web search for its exact title in quotation marks). Chase again from anything new. Each chase is a log entry with method `backward` or `forward` and the seed as its query.

## Saturation: when to stop

No standard fixes a number; this is a Horus convention. Each research question in each language is a cell: a question can be saturated in English and barely opened in Arabic. A cell is saturated when all four hold:

1. Every family the brief requires has been searched in that language, or is logged as not applicable with the reason.
2. Since the last search that found a new source, three different searches (another string or another place, not a repeat) found none, each screened to depth: every result a web search returned, or the first 100 records of a database query.
3. In that same closing sequence, one backward and one forward chase found none.
4. The known-item check holds: the strings retrieved the key sources named in the brief, by the client or in interviews. A miss means a block is wrong: fix it and rerun.

`horus-evidence search-log summary` computes tests 2 and 3; 1 and 4 are judgement. A run that spends its budget first reports `stopped_on_budget` and the failing test; the Principal funds another run or states the gap. For the evidence behind a headline recommendation, raise three to five.

## The search log

One entry per search, appended during the run with `horus-evidence search-log add` to `analysis/literature/search-log-<run id>.jsonl`: date, run, research question, family, source (database, portal or engine), method (`query`, `browse`, `backward`, `forward`), language, the exact query, filters, hits where reported, and four counts. `screened`: results whose title and summary were read. `read`: documents read in full. `included`: results that meet the rules above. `new`: included sources the ledger did not hold, the yield that saturation watches. A search that finds nothing is logged too.

In state the log lives in existing records. The researcher ends the run with `horus-evidence search-log export --run <id>` and stores the array in its `research_memo` record as `content.search_log[]`, with `content.saturation[] {language, status, basis}` and `content.not_obtained[]`. The Principal keeps one `analyses` record of kind `literature_review` titled "Literature review: <topic>": `question` the review question; `inputs` the memo and source ids; `method_notes` the blocks, strings, rules and every departure from this protocol; `content` the counts, cells and coverage statement; `limitations` the limits admitted; `findings` what the literature says, with evidence ids.

## Fan-out and merge

For a literature strand, one researcher per cell; a narrow factual question can take both languages in one run. Arabic and English material sit on different platforms under different vocabulary, and a run given both spends its budget on the easier English literature. Each brief carries the search plan set out in `research-memo.md`. A lead in the other language goes into follow-ups.

The Principal merges:

1. Run `horus-evidence search-log summary` and read each memo's saturation status.
2. `list` the review's sources to a JSON file and run `horus-evidence search-log dedupe`, which groups records sharing a DOI, a URL or a title once Arabic and Latin spelling variants are removed. Judge the rest by eye: a working paper and its journal version, an Arabic original and its translation (the authentic text is the source), one statistic republished. Keep one record, repoint `evidence.sources`, set the other to `superseded`; never delete.
3. Where Arabic and English sources disagree, the evidence is `contested` and both sides stay visible (`ledger-protocol.md`).
4. Commission second-wave runs for unsaturated cells and cross-language leads, or accept the gap.
5. Write the review record and the coverage statement.

## The coverage statement

It goes in the method annex of any deliverable that relies on the review, with one sentence in the executive summary. Search, screening and reading counts come from `horus-evidence search-log summary`; sources by tier and language from the ledger.

> This review asked: [question]. Searches ran from [date] to [date] in Arabic and English: [n] searches in [n] databases, portals and search engines, across [n] of seven source families. [n] results were screened by title and summary, [n] documents were read in full and [n] sources are relied on ([n] official statistics, legal texts or peer-reviewed studies; [n] in Arabic). Searching stopped when further searches and citation chasing returned nothing new in [n] of [n] question and language pairs; in the others the research budget ended first: [which]. Not searched: subscription databases ([names]), material behind logins, documents not published online. [n] relevant documents were identified but not obtained; listed in the annex.

The statement always carries the dates, the languages, the stopping status and what was not searched; drop a sentence only when its count is zero. For `primary: ar` write it in formal Arabic with fixed terms: مراجعة سريعة منظمة للأدبيات (never مراجعة منهجية, which claims a systematic review), سجل البحث, تتبع الاستشهادات المرجعية, قواعد البيانات المدفوعة, مستندات تعذر الحصول عليها.

## Record contents

The `literature_review` record carries `content {review_question, concept_blocks[] {block, terms {ar[], en[]}}, eligibility {include[], exclude[]}, cells[] {rq, language, run, memo: → ANA, status: saturated|stopped_on_budget, basis}, counts {searches, screened, read, included, by_tier, by_language, duplicates_merged, not_obtained}, not_searched[] {source, reason}, coverage_statement}`. Each `research_memo` of the review carries `content.search_log[]`, `content.saturation[] {language, status, basis}`, `content.not_obtained[] {citation, reason}`.

Source: Collins and others, The Production of Quick Scoping Reviews and Rapid Evidence Assessments (Joint Water Evidence Group, 2015); MacDonald and others, Searching for studies (Campbell Systematic Reviews, 2024); Garritty and others, updated Cochrane rapid review methods guidance (BMJ, 2024); the PRISMA 2020 statement (BMJ, 2021) and PRISMA-S (Systematic Reviews, 2021); the PRESS 2015 Guideline Statement (Journal of Clinical Epidemiology, 2016); Wohlin, Guidelines for snowballing in systematic literature studies (2014). The saturation rule and coverage wording are Horus conventions.
