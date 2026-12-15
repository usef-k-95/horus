# Illustrative: e-invoicing for micro, small and medium firms

> **Illustrative.** The numbers are invented to show the method. They are not estimates for any country and must not be quoted as evidence.

**Question.** Which way of bringing smaller firms onto e-invoicing gives the most value to society, and who bears the cost?

## Conventions

- Money: EGP million, real, constant 2026 prices; present values at 2027.
- Horizon: 2027 to 2036 (10 years); end-of-year flows.
- Discounting: a flat real rate of 10.0% (ASM-001; Illustrative engagement assumption: no official social discount rate is published for this jurisdiction; agree the rate with the client and show the low and high values.).
- Counterfactual: Voluntary e-invoicing continues as today: firms join at the current slow pace and buy commercial software.
- Run: horus_appraisal 2.0.0, specification hash fa6280945776, seed 20261213, 20,000 Monte Carlo runs.

## Results by option against the counterfactual

| Option | PV costs (EGP million) | PV benefits (EGP million) | NPSV (EGP million) | BCR | P10 to P90 | P(NPSV > 0) | P(best) | Rank |
|---|---|---|---|---|---|---|---|---|
| A. Voluntary, with incentives | 714 | 2,800 | 2,090 | 3.9 | 1,100 to 3,070 | >99% | 2% | 2 |
| B. Phased mandate, free tool | 3,000 | 7,100 | 4,200 | 2.4 | 1,900 to 6,300 | >99% | 98% | 1 |
| C. Immediate mandate | 11,000 | 9,400 | -1,500 | 0.86 | -5,200 to 1,200 | 20% | 0% | 3 |

NPSV is the net present social value: transfers between parties (taxes, subsidies, incentive payments) are left out of it and shown in the view of each party below. Figures are rounded to the precision the ranges justify (two or three significant figures).

## Who gains and who pays (present value)

| Option | firms | government | Sum (= NPSV) |
|---|---|---|---|
| A. Voluntary, with incentives | -410 | 2,500 | 2,090 |
| B. Phased mandate, free tool | -2,100 | 6,300 | 4,200 |
| C. Immediate mandate | -11,000 | 9,500 | -1,500 |

Budget view (government, EGP million; undiscounted cumulative to 2036):

| Option | Budget NPV | Cumulative, real | Cumulative, current prices |
|---|---|---|---|
| A. Voluntary, with incentives | 2,500 | 4,650 | 11,300 |
| B. Phased mandate, free tool | 6,300 | 11,300 | 26,000 |
| C. Immediate mandate | 9,550 | 14,300 | 28,200 |

## Distribution by firm size

Party: firms; per-unit figures in EGP per firm, present value; income basis: present value of income per unit over the horizon.

| Option | Group | Net (EGP million) | Net per unit | Cost per unit | Cost / income |
|---|---|---|---|---|---|
| A | micro | -263 | -657 | 2,830 | 0.07% |
| A | small | -263 | -4,380 | 20,600 | 0.04% |
| A | medium | 116 | 11,600 | 100,000 | 0.02% |
| B | micro | -1,310 | -3,290 | 6,470 | 0.16% |
| B | small | -1,190 | -19,900 | 56,200 | 0.10% |
| B | medium | 362 | 36,200 | 296,000 | 0.05% |
| C | micro | -6,990 | -17,500 | 22,800 | 0.56% |
| C | small | -4,070 | -67,900 | 118,000 | 0.22% |
| C | medium | -30.1 | -3,010 | 375,000 | 0.06% |

- Option A: disproportionate: the cost falls hardest on micro firms (0.07% of turnover for micro firms against 0.02% for medium firms)
- Option B: disproportionate: the cost falls hardest on micro firms (0.16% of turnover for micro firms against 0.05% for medium firms)
- Option C: disproportionate: the cost falls hardest on micro firms (0.56% of turnover for micro firms against 0.06% for medium firms)

## What moves the answer

One-way sensitivity for option B (net present value at the low and high value of each assumption, others central):

| Assumption | At low | At high | Swing |
|---|---|---|---|
| Hours saved per invoice | 1,100 | 7,200 | 6,100 |
| Invoices per firm | 2,120 | 6,180 | 4,060 |
| Cost of staff time | 2,800 | 5,830 | 3,030 |
| Running cost, free tool | 4,810 | 2,870 | 1,940 |
| Compliance under a phased mandate | 3,120 | 4,630 | 1,510 |
| Set-up cost, free tool | 4,470 | 3,340 | 1,130 |
| Discount rate | 4,700 | 3,670 | 1,030 |
| Running cost, commercial software | 3,880 | 4,690 | 810 |

Switching values (the value at which the option's net present value changes sign; a multiplier applies to every group's value):

| Option | Assumption | Switching value | Within stated range |
|---|---|---|---|
| A | Invoices per firm | ×0.21 | no |
| A | Hours saved per invoice | ×0.21 | no |
| A | Cost of staff time | ×0.21 | no |
| A | Set-up cost, free tool | ×4.7 | no |
| A | Running cost, free tool | ×2.9 | no |
| A | Most firms that would join with incentives | 0.126 | no |
| B | Invoices per firm | ×0.39 | no |
| B | Hours saved per invoice | ×0.39 | no |
| B | Cost of staff time | ×0.39 | no |
| B | Set-up cost, free tool | ×5 | no |
| B | Running cost, free tool | ×3.2 | no |
| B | Compliance under a phased mandate | 0.282 | no |
| C | Discount rate | 0.00867 | no |
| C | Invoices per firm | ×1.2 | yes |
| C | Hours saved per invoice | ×1.2 | yes |
| C | Cost of staff time | ×1.2 | yes |
| C | Tax administration saving per firm | ×3.8 | no |
| C | Set-up cost, commercial software | ×0.63 | no |
| C | Running cost, commercial software | ×0.72 | yes |

Break-even between the two leading options:

| Assumption | Between | Value | Within stated range |
|---|---|---|---|
| Invoices per firm | B and A | ×0.50 | no |
| Hours saved per invoice | B and A | ×0.50 | yes |
| Cost of staff time | B and A | ×0.50 | no |
| Set-up cost, free tool | B and A | ×5.3 | no |
| Running cost, free tool | B and A | ×3.5 | no |
| Compliance under a phased mandate | B and A | 0.600 | no |

Scenarios (net present social value):

| Scenario | A | B | C | Ranking |
|---|---|---|---|---|
| Slower voluntary joining | 1,600 | 4,110 | -1,590 | B > A > C |
| Set-up costs half as high again | 1,970 | 3,790 | -3,640 | B > A > C |
| Weaker compliance with a mandate | 2,090 | 2,780 | -1,630 | B > A > C |

## Multi-criteria assessment

Weights: Illustrative weights; in an engagement they are set with the client before options are scored.

| Option | Score | Rank | Ranked first when weights vary |
|---|---|---|---|
| A | 0.64 | 2 | <1% |
| B | 0.81 | 1 | >99% |
| C | 0.26 | 3 | 0% |

Weights varied around the stated ones (4,000 draws, Dirichlet concentration 20.0).

- budget: the first-ranked option changes when its weight share moves from 20% to 64% (B to C).
- micro_burden: the first-ranked option changes when its weight share moves from 20% to 60% (B to A).
- deliverability: the first-ranked option changes when its weight share moves from 15% to 100% (B to A).
- legal_readiness: the first-ranked option changes when its weight share moves from 10% to 47% (B to A).

## Cost-effectiveness

Outcome: Extra firm-years on e-invoicing; ratio in EGP per firm-year.

| Option | Cost per unit of outcome | Status | Incremental ratio | Against |
|---|---|---|---|---|
| A | 595 | frontier | – | – |
| B | 1,210 | frontier | 1,780 | A |
| C | 3,250 | frontier | 8,990 | B |

## Quantified risks

In EGP million (undiscounted, real); the expected cost is in the central case and each risk is drawn as an event in the Monte Carlo.

| Option | Risk | Probability | Expected cost | P90 cost |
|---|---|---|---|---|
| A | free_tool_delay | 30% | 23 | 86.6 |
| B | free_tool_delay | 30% | 23 | 86.6 |
| B | platform_failure | 12% | 19.6 | 113 |
| C | legal_challenge | 35% | 91 | 313 |
| C | platform_failure | 12% | 19.6 | 113 |

## Impact simulations

### Firms issuing e-invoices (adoption)

Equations:

- voluntary(t) = s0 + (ceiling - s0) x F(t+1), F(tau) = (1 - exp(-(p+q) tau)) / (1 + (q/p) exp(-(p+q) tau))
- mandated(year) = compliance x min(1, (year - mandate_year + 1) / ramp_years) from the mandate year
- share = max(voluntary, mandated); new = share - share of the year before

Limits:

- Adopters never revert; each firm or household decides once.
- Every member of a group behaves like the group average; spread within a group is not modelled.
- Enforcement is summarised by the compliance rate; its cost and its effect over time are separate inputs.
- The coefficients come from comparators or judgement; a mandate's ramp is linear by assumption.

Validation before use:

- Back-test: fit p and q to a comparator's observed uptake and compare the fitted curve with its later years.
- Check the first years against the latest observed uptake in the baseline.

### Compliance costs and time saved (compliance)

Equations:

- adopters = firms x share; newcomers = firms x new
- one_off = newcomers x one_off_per_firm; recurring = adopters x recurring_per_firm
- time_saving = adopters x actions_per_firm x hours_saved_per_action x tariff x (1 + overhead)
- burden = (one_off + recurring) / (firms x turnover_per_firm)

Limits:

- Each class is represented by its average firm; the smallest firms in a class bear more than the average shows.
- Costs scale with adoption; learning effects and falling software prices are not modelled unless given as inputs.
- Exit, informality and price pass-through to customers are not modelled; the burden ratio flags where they become likely.

Validation before use:

- Price the obligations with firms in interviews or a short survey by size class (the SME test needs micro and small firms directly).
- Compare per-firm costs with vendor price lists and with comparator assessments.

## Checks and warnings

Status: **warn**.

- 49 of 49 checks passed.
- Warning: Option A: the net flow in the last year is still 100% of its peak; effects continue past the horizon, so consider a residual value or a longer horizon, and say so.
- Warning: Option B: the net flow in the last year is still 99% of its peak; effects continue past the horizon, so consider a residual value or a longer horizon, and say so.

## Caveats

- Illustrative: the numbers are fictional and demonstrate the method; they are evidence of nothing.
- Assumptions not yet agreed with the client: ASM-001, ASM-002, ASM-003, ASM-004, ASM-005, ASM-006, ASM-007, ASM-008, ASM-009, ASM-010, ASM-011, ASM-012 and others.
- Better data for tax policy and for public statistics is not valued.
- Firms that leave the formal economy rather than comply are not modelled; the immediate mandate makes this more likely.

## Assumptions

| Record | Assumption | Value | Low | High | Distribution | Unit | Basis | Status |
|---|---|---|---|---|---|---|---|---|
| ASM-001 | Discount rate | 0.100 | 0.0800 | 0.120 | point | fraction a year | convention | proposed |
| ASM-002 | Inflation for the budget view | 0.120 | – | – | point | fraction a year | expert_judgement | proposed |
| ASM-003 to ASM-005 | Firms | micro 400,000 / small 60,000 / medium 10,000 | – | – | point | firm | expert_judgement | proposed |
| ASM-006 to ASM-008 | Share already issuing e-invoices (baseline) | micro 0.0200 / small 0.0800 / medium 0.250 | – | – | point | fraction | expert_judgement | proposed |
| ASM-009 to ASM-011 | Turnover per firm | micro 600,000 / small 8,000,000 / medium 90,000,000 | – | – | point | EGP per firm a year | expert_judgement | proposed |
| ASM-012 to ASM-014 | Invoices per firm | micro 600 / small 3,000 / medium 15,000 | micro 420 / small 2,100 / medium 10,500 | micro 780 / small 3,900 / medium 19,500 | triangular | invoice per firm a year | expert_judgement | proposed |
| ASM-015 to ASM-017 | Hours saved per invoice | micro 0.0300 / small 0.0400 / medium 0.0500 | micro 0.0150 / small 0.0200 / medium 0.0300 | micro 0.0450 / small 0.0600 / medium 0.0700 | triangular | hour per invoice | expert_judgement | proposed |
| ASM-018 to ASM-020 | Cost of staff time | micro 60 / small 90 / medium 140 | micro 48 / small 72 / medium 112 | micro 75 / small 112 / medium 175 | triangular | EGP per hour | expert_judgement | proposed |
| ASM-021 to ASM-023 | Tax administration saving per firm | micro 150 / small 600 / medium 2,500 | micro 50 / small 300 / medium 1,500 | micro 250 / small 900 / medium 3,500 | triangular | EGP per firm a year | expert_judgement | proposed |
| ASM-024 to ASM-026 | Unpaid VAT per firm | micro 4,000 / small 30,000 / medium 120,000 | micro 2,000 / small 15,000 / medium 60,000 | micro 6,000 / small 45,000 / medium 180,000 | triangular | EGP per firm a year | expert_judgement | proposed |
| ASM-027 | Share of the VAT gap closed | 0.500 | 0.300 | 0.700 | pert | fraction | expert_judgement | proposed |
| ASM-028 to ASM-030 | Set-up cost, commercial software | micro 6,000 / small 25,000 / medium 120,000 | micro 4,500 / small 20,000 / medium 100,000 | micro 10,000 / small 40,000 / medium 180,000 | pert | EGP per firm | expert_judgement | proposed |
| ASM-031 to ASM-033 | Set-up cost, free tool | micro 1,000 / small 6,000 / medium 100,000 | micro 500 / small 4,000 / medium 80,000 | micro 2,500 / small 10,000 / medium 150,000 | pert | EGP per firm | expert_judgement | proposed |
| ASM-034 to ASM-036 | Running cost, commercial software | micro 1,500 / small 6,000 / medium 24,000 | micro 1,000 / small 4,500 / medium 18,000 | micro 2,500 / small 9,000 / medium 36,000 | pert | EGP per firm a year | expert_judgement | proposed |
| ASM-037 to ASM-039 | Running cost, free tool | micro 300 / small 2,000 / medium 20,000 | micro 150 / small 1,200 / medium 15,000 | micro 600 / small 3,500 / medium 30,000 | pert | EGP per firm a year | expert_judgement | proposed |
| ASM-040 | Extra set-up cost when rushed | 0 | – | – | point | fraction | convention | proposed |
| ASM-041 | Extra set-up cost when rushed | 0.250 | 0.100 | 0.500 | pert | fraction | expert_judgement | proposed |
| ASM-042 | Spontaneous joining rate | 0.0100 | 0.00500 | 0.0200 | triangular | fraction a year | expert_judgement | proposed |
| ASM-043 | Joining by imitation | 0.150 | 0.0800 | 0.250 | triangular | fraction a year | expert_judgement | proposed |
| ASM-044 | Most firms that would join voluntarily | 0.600 | 0.450 | 0.700 | triangular | fraction | expert_judgement | proposed |
| ASM-045 | Spontaneous joining with incentives | 0.0400 | 0.0200 | 0.0600 | triangular | fraction a year | expert_judgement | proposed |
| ASM-046 | Joining by imitation with incentives | 0.300 | 0.200 | 0.400 | triangular | fraction a year | expert_judgement | proposed |
| ASM-047 | Most firms that would join with incentives | 0.800 | 0.650 | 0.900 | triangular | fraction | expert_judgement | proposed |
| ASM-048 | First year of the mandate | – | – | – | point | calendar year | convention | proposed |
| ASM-049 | Compliance with a mandate | 1 | – | – | point | fraction | convention | proposed |
| ASM-050 | Compliance under a phased mandate | 0.900 | 0.750 | 0.970 | pert | fraction | expert_judgement | proposed |
| ASM-051 | Compliance under an immediate mandate | 0.800 | 0.600 | 0.900 | pert | fraction | expert_judgement | proposed |
| ASM-052 | Years for compliance to build up | 1 | – | – | point | number | convention | proposed |
| ASM-053 | Platform upgrade cost | 400 | 350 | 550 | triangular | EGP million | expert_judgement | proposed |
| ASM-054 | Platform cost per firm | 100 | 60 | 150 | triangular | EGP per firm a year | expert_judgement | proposed |
| ASM-055 | Free tool build cost | 100 | 80 | 160 | triangular | EGP million | expert_judgement | proposed |
| ASM-056 | Free tool running cost | 20 | – | – | point | EGP million a year | expert_judgement | proposed |
| ASM-057 | Help desks | 60 | – | – | point | EGP million a year | expert_judgement | proposed |
| ASM-058 | Awareness campaign | 30 | – | – | point | EGP million a year | expert_judgement | proposed |
| ASM-059 to ASM-061 | Incentive per joining firm | micro 1,500 / small 4,000 / medium 0 | – | – | point | EGP per firm | expert_judgement | proposed |
| ASM-062 | Enforcement cost per firm | 100 | 60 | 150 | triangular | EGP per firm a year | expert_judgement | proposed |
