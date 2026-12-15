---
name: horus-policy
description: How Horus designs, appraises and plans policy across six pathways: problem classification, option design, guiding principles, the appraisal standard (cost-benefit, distributional, sensitivity and impact simulation on every option, with the horus_appraisal toolkit), implementation and communication planning.
---

# Horus policy design and appraisal

The method adapts to the problem. After intake the Principal classifies the problem (`references/pathways/classification.md`) and selects a primary pathway, sometimes with a secondary one. Each pathway pack in `references/pathways/` sets the diagnostic lens, the option logic, the appraisal method, the stakeholder emphasis, the Tier 2 deliverables and the gate variants. Regulatory impact assessment is the regulatory pathway's appraisal method, not the default for everything.

## Option design (`references/option-design.md`)

Build the long list from the pathway's option logic and from precedents in the evidence ledger; always include do-nothing; screen against the brief's objectives and the emerging guiding principles; keep a short list of two to four options plus variants or packages. Every option carries a theory of change (`options.mechanism`) and its design parameters.

## Guiding principles and political directives (`references/guiding-principles.md`)

Draft five to seven candidate principles from the brief, the decision-maker lens and the diagnosis; prepare the directive questions (red lines, fiscal envelope, mandatory versus voluntary, timing against the political calendar); pre-test against the stakeholder reaction matrix; record the validated principles and directives as `decisions` and convert them into criteria weights for the comparison.

## Appraisal (`references/appraisal-standard.md`, `references/impact-simulation.md`, `references/appraisal/`)

Every option gets four analyses: cost-benefit (or cost-effectiveness), distributional, sensitivity and an impact simulation, at the depth `proportionality_level` sets (`light`, `standard`, `full`); anything not applicable is justified, confirmed in the methodology decision and recorded in the appraisal. `impact-simulation.md` matches the model to the question and sets data, validation, behavioural response, uncertainty and the two-sentence explanation for a minister. One method file per kind: `ria.md`, `strategic-options.md`, `operating-model.md`, `delivery-intervention.md`, `business-case.md`, `service-concept.md`. The analyst writes the `appraisals` record with the kind's method block.

Toolkit `horus_appraisal` (`references/appraisal/model-specification.md`): one specification per model, merged from a shared base and one file per option, run from the engagement folder with `HORUS_WORKSPACE="$PWD" "$HORUS_BACKEND_DIR/uvw" run --no-sync python -m horus_appraisal run <spec>... --out <folder> --workspace .` (`check` validates; `example` runs the illustrative e-invoicing case; `schedules` lists the discount schedules). It evaluates every option and the counterfactual on the same random draws through simulation components (`adoption`, `compliance`, `stock_flow`, `behaviour`, `tax_transfer`) and writes the social, fiscal and party views, incidence by group, Monte Carlo ranges, one-way sensitivity, switching and break-even values, scenarios, cost-effectiveness and multi-criteria results, validation checks, exhibit specifications in Arabic and English and the appraisal blocks. Every input is an `assumptions` id, cross-checked against the register.

## Feasibility and politics (`references/feasibility-scoring.md`)

Overton-window placement, veto players, coalition requirements, timing. Political feasibility is scored with evidence from interviews and the reaction matrix, never asserted.

## Implementation and communication (`references/implementation-planning.md`, `references/communication-planning.md`)

Delivery chain, sequencing and quick wins, instruments and institutions, budget and capacity, KPIs and monitoring, risks; audiences, narrative and message house, proof points from the ledger, channels and sequencing, Q&A and opposition handling. Both become `analyses` records of kind `implementation_plan` and `communication_plan` and the corresponding Tier 2 documents.
