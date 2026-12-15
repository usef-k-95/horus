# Data sources

Where Horus takes its numbers from, how often each source publishes, how to cite it and how far to trust it. The
recommendations Horus writes inform government decisions that affect millions of people: a number from the wrong
place, the wrong vintage or the wrong unit can mislead a minister. Official and international sources come first,
every figure is traced to the table it came from, and every figure that matters is checked against a second source.

**When Horus uses this:** every `researcher` run that gathers data, every `analyst` run that sets an assumption, and
the Principal before any figure goes into a deliverable. Grading is in `source-tiers.md`, the ledger in
`ledger-protocol.md`, the programmatic pulls in `data-connectors.md`.

## The rules for a number

1. **From the producer.** Take the figure from the body that produces it (the statistics office, the ministry, the
   central bank, the international organisation's own database), not from a report, an article or a site that
   repeats it. A secondary citation is a lead to the primary, never the source.
2. **Fully identified.** The source record names the issuing body, the dataset or table and its series code, the
   edition or vintage, the date retrieved, and the exact query or URL; the evidence record carries the value with its
   unit, period, geography, currency and price base. A snapshot of the page, the file or the raw response is in
   `library/`.
3. **Computed, not copied.** A derived figure (a share, a growth rate, a per-capita value, a conversion, a total) is
   computed in the model or in a recorded analysis from the recorded inputs, never written from memory or done in
   the head. Conversions use the exchange rate of the same date and source; real values name their deflator and
   base year.
4. **Cross-checked.** A figure that drives a conclusion is checked against a second, independent source (one Tier A
   source, or two independent Tier B sources, is the validation rule). When sources disagree, record both, say
   which one is used and why (definition, coverage, vintage), and show the difference where it matters.
5. **Consistent.** One table, one source and one vintage. Totals add up; shares sum to their whole; units, scales
   (thousands, millions, billions) and calendar against fiscal years are checked (Egypt's fiscal year runs from
   1 July to 30 June). Estimates and projections are labelled as such with their edition.
6. **Current.** Monthly and daily series are re-pulled before the final deliverable, and the deliverable's source
   line gives the date of the data.
7. **Honest about gaps.** Where no credible figure exists, say so and give a range with its basis, or leave the cell
   empty with a note. Never fill a gap with an unsourced number.

## The standing sources for commodities, trade, energy and public finance

| What it gives | Source | Frequency | Tier and use |
|---|---|---|---|
| مؤشرات وزارة المالية الواردة في التقرير المالي الشهري: revenue, expenditure, deficit, debt and financing of the Egyptian budget | [Ministry of Finance of Egypt, the monthly financial report](https://mof.gov.eg/ar) | Monthly | A: the official fiscal record. Cite the report's month and table; the fiscal year runs July to June |
| أسعار شهرية للحبوب والزيوت النباتية والسكر وكُسب الصويا، كما يغطي الأسمدة والمعادن والطاقة: monthly prices of grains, vegetable oils, sugar, soybean meal, fertilisers, metals and energy | [World Bank Commodity Price Data, the Pink Sheet](https://www.worldbank.org/en/research/commodity-markets) | Monthly | A: the reference series for international commodity prices. Cite the edition (month) and the series, with its market and delivery basis |
| مؤشر أسعار الغذاء العالمي ومؤشرات فرعية للحبوب والزيوت النباتية والسكر واللحوم والألبان: the FAO Food Price Index and its cereals, vegetable oils, sugar, meat and dairy sub-indices | [FAO Food Price Index](https://www.fao.org/worldfoodsituation/FoodPricesIndex/en) | Monthly | A: an index (2014–2016 = 100), not a price; recent months are revised |
| أسعار شهرية للسلع الأولية (غذاء، معادن، طاقة): monthly primary commodity prices for food, metals and energy | [IMF Primary Commodity Prices](https://www.imf.org/en/Research/commodity-prices) | Monthly | A: a second series against the Pink Sheet; definitions differ by commodity, so name the series used |
| وضع سوق القمح والأرز والذرة وفول الصويا والتوقعات: the market situation and outlook for wheat, rice, maize and soybeans | [AMIS Market Monitor](https://www.amis-outlook.org/) | Monthly | B: an inter-agency assessment (G20 Agricultural Market Information System); use it for the market reading and the outlook, and the underlying balances from their producers |
| الإنتاج والاستهلاك والتجارة والمخزون الختامي للحبوب والبذور الزيتية والزيوت بحسب الدولة: production, consumption, trade and ending stocks of grains, oilseeds and oils by country | [USDA WASDE and PSD Online](https://apps.fas.usda.gov/psdonline/app/index.html#/app/home) | Monthly | A as the US government's official estimates; for another country's figures, label them as USDA estimates and compare with the national source |
| عقود آجلة للقمح والذرة وفول الصويا وزيت الصويا وكُسب الصويا: futures for wheat, maize, soybeans, soybean oil and soybean meal | [CME Group (CBOT)](https://www.cmegroup.com/) | Daily | A for the exchange's own settlement price of a named contract on a named date; a futures price is the market's expectation, not a forecast and not a spot price |
| أسعار النفط العالمية: world oil prices (Brent, WTI) | [Investing.com](https://www.investing.com/) | Daily | D: a market-data aggregator. Use it for the latest daily quote, and cite official series for the record: the Pink Sheet and IMF monthly averages, and the daily spot series of the US Energy Information Administration (eia.gov) |
| واردات CIF وصادرات FOB لكل دولة وسلعة: imports (CIF) and exports (FOB) by country and commodity | [UN Comtrade](https://comtradeplus.un.org/) | Monthly and annual | A: the countries' own reported trade statistics by HS code. Mirror data (a partner's report) is labelled as such; imports are CIF and exports FOB, so the two sides of one flow differ |
| بيانات الصادرات والواردات: exports and imports | [ITC Trade Map](https://www.trademap.org/) | Monthly and annual | B: built on Comtrade and national data, with mirror estimates where a country does not report; good for market shares and quick comparisons, with the primary figure checked in Comtrade |
| أسعار شهرية للمعادن (نحاس، ألومنيوم، خام الحديد وغيرها) والذهب والفضة: monthly prices of metals (copper, aluminium, iron ore and others), gold and silver | [World Bank Commodity Price Data](https://www.worldbank.org/en/research/commodity-markets) | Monthly and annual | A: the Pink Sheet's metals and precious metals series |
| الطاقة الإنتاجية والإنتاج والتجارة والاستهلاك، وأغلب البيانات للأعضاء وجزء منها عام: fertiliser capacity, production, trade and consumption (most data for members, part public) | [IFASTAT, the International Fertilizer Association](https://www.ifastat.org/) | Annual and periodic | B: industry data; use the public part, cite the table, and check against FAOSTAT |
| استخدام وإنتاج وتجارة الأسمدة بحسب الدولة (بالعنصر الغذائي أو بالمنتج): fertiliser use, production and trade by country, by nutrient or by product | [FAOSTAT, Fertilizers](https://www.fao.org/faostat) | Annual | A: say whether the figure is by nutrient (N, P₂O₅, K₂O) or by product, which are not comparable |

## Sources for everything else

**Egypt.** The national producer comes first for every Egyptian figure.

- الجهاز المركزي للتعبئة العامة والإحصاء (CAPMAS, capmas.gov.eg): the census, population, the labour force survey, the household income, expenditure and consumption survey (HIECS), prices and inflation, foreign trade, industry and agriculture, the statistical yearbook. A.
- البنك المركزي المصري (Central Bank of Egypt, cbe.org.eg): exchange rates, monetary and banking statistics, core inflation, the balance of payments, external debt. A.
- وزارة المالية (Ministry of Finance, mof.gov.eg): the budget, the final accounts, the monthly financial report, debt. A.
- وزارة التخطيط والتنمية الاقتصادية والتعاون الدولي (mped.gov.eg): growth, investment, the plan and its follow-up reports. A.
- مركز المعلومات ودعم اتخاذ القرار بمجلس الوزراء (IDSC, idsc.gov.eg): analyses and indicators for the Cabinet. B, with the primary figure taken from its producer.
- The ministry, authority or regulator concerned (supply and internal trade, agriculture, electricity, petroleum, health, education, investment, the Financial Regulatory Authority, the Egyptian Tax Authority), for its own administrative data. A for its own records.
- الجريدة الرسمية والوقائع المصرية for laws, decrees and decisions, cited by number and year; parliamentary records of مجلس النواب. A.

**The region.** The national statistics offices and central banks of each country (for example GASTAT and SAMA in Saudi Arabia, the Federal Competitiveness and Statistics Centre and the Central Bank of the UAE, the Statistics Centre Abu Dhabi and the Dubai Statistics Center), GCC-Stat, the Arab Monetary Fund, and ESCWA. A for a country's own official statistics, B for regional compilations.

**International.**

- World Bank: World Development Indicators and the data catalogue (data.worldbank.org), the Poverty and Inequality Platform, Enterprise Surveys, Global Economic Prospects, the Microdata Library, and country reports. A for flagship datasets, B for reports.
- IMF: the World Economic Outlook database, International Financial Statistics, Government Finance Statistics, the balance of payments and trade databases, and Article IV staff reports (data.imf.org, imf.org). A for the databases (projections are labelled as forecasts with their edition), B for the reports' analysis.
- The United Nations: UNdata, the SDG database (UNSD), World Population Prospects (UN DESA), the Human Development Report (UNDP), UNCTADstat, UNESCO's Institute for Statistics, UNICEF data, and ESCWA. A for official statistical databases, B for reports.
- WHO: the Global Health Observatory and country data (who.int/data). A.
- ILO: ILOSTAT (ilostat.ilo.org), national-source rows A and modelled estimates B.
- FAO: FAOSTAT, GIEWS country briefs and the food price monitoring tools. A for FAOSTAT, B for briefs.
- OECD: the OECD Data Explorer, and the OECD-FAO Agricultural Outlook for projections. A for data, projections labelled.
- Energy: the US Energy Information Administration (eia.gov) for daily and monthly prices and international energy data, OPEC's Monthly Oil Market Report, the IEA's public data. A for EIA series, B for the monthly reports.
- Trade policy: the WTO's tariff and trade data (stats.wto.org). A.

## How each becomes a record

A pull through a connector (`horus-evidence worldbank`, `imf`, `oecd`) prints the source record body; a table read from a
publisher's site is snapshotted with `horus-evidence snapshot` and recorded by hand in the same form: the publisher, the
title of the release with its month or edition, the table or series, the URL or the query, the retrieval date. One
evidence record per figure used, with unit, period, geography, currency and price base. A paid or members-only source
that could not be read is listed as not obtained and supports nothing.
