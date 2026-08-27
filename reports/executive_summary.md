# Executive Summary: Claim Denial Analysis

**Prepared by:** Jordan Shamukiga, Revenue Cycle Analyst
**Date:** August 2026
**Audience:** CFO, Revenue Cycle Leadership, Patient Financial Services

---

## The Business Problem

Roughly 7 in every 100 third-party claims are denied on first submission. Each denial is more expensive than it looks. The cost of care has already been spent, the encounter has already been coded, and the claim has already been billed. Now that claim needs a second or third full touch before any cash arrives, and a meaningful share of denied claims are never reworked at all, which means the revenue is written off. Across a year of claims, denials at this facility represent close to $9.5 million in contractual revenue placed at risk.

The question leadership needs answered is not "do we have denials." Every hospital does. The question is where the denied dollars actually concentrate, how many of them we could have prevented, and what a defensible dollar figure is for the cash we could still recover. This analysis answers all three.

---

## What We Did

We analyzed a full year of claim-line data covering claim status, payer, service line, billed and allowed amounts, denial reason codes, and the number of days each claim spent in accounts receivable. Before measuring anything, we removed two items that are constantly and wrongly counted as denials: contractual write-downs (the agreed difference between our charge and the negotiated rate) and patient-responsibility balances (deductible, coinsurance, copay). Neither is appealable, and leaving them in would have overstated our denial rate and inflated any recovery estimate. Every number in this summary reflects true denials only.

---

## The Five Findings That Matter

**1. Our denial rate is above best practice, and the leak is in claim quality, not follow-up speed.**
The denial rate sits around 7.3% against a best-practice target under 5%, and net collection is a few points under target. Days in accounts receivable, by contrast, are close to benchmark. That combination points the fix at the front end of the process, where claims are created, rather than at the collections team, which is performing.

**2. A handful of reason codes own most of the lost money.**
Missing authorization is the single largest bucket of denied dollars by a wide margin, and roughly the top six reason codes account for about three-quarters of everything denied. Most of those top codes are preventable, meaning a process change before the claim went out could have stopped them. This is the finding that sets the priority list: the largest opportunity is authorization and eligibility work, not a bigger appeals operation.

**3. One payer is genuinely broken; two others just carry the volume.**
Aetna Managed Care denies at roughly twice the rate of every other payer, posts the worst net collection rate of the group, and here is the actionable part: about 90% of its denials are preventable and cluster in authorization codes. That pattern is the fingerprint of a payer whose authorization requirements changed faster than our claim edits kept up. It is a payer-relations conversation plus a system edit, not a claim-by-claim fight. Medicare and BlueCross, by contrast, have healthy denial rates; they show large denied-dollar totals only because they carry the most volume.

**4. Emergency will always deny high, and that is not a staff problem.**
Emergency has the highest denial rate of any service line, driven by eligibility. This is structural. We are required to treat the patient before coverage can be verified. The realistic goal for the ED is catching coverage after the fact through a back-end eligibility sweep, not preventing the denial up front. Setting that expectation correctly saves the team from chasing a number that cannot be driven to zero.

**5. Denied dollars sit in accounts receivable far longer than clean ones.**
Clean claims settle inside 60 days. Denied and reworked claims pile up in the 61-to-120-day range because every denial restarts the billing clock. The longer a denied claim sits, the more likely it crosses a filing or appeal deadline and becomes a permanent write-off. Preventing a denial therefore does two things at once: it saves the write-off, and it pulls cash forward by two to four months.

---

## The Money: Two Numbers for the CFO

### Recoverable cash we are leaving on the table

Not every denial is worth chasing. Some are genuinely dead (a terminated policy, an exact duplicate, a claim past the filing deadline). Among the denials that *are* recoverable, close to $4.8 million is currently sitting un-worked, meaning no appeal was ever filed. At a realistic appeal work rate and the overturn rate we are already achieving on the appeals we do file, that backlog converts to approximately **$2.3 million in incremental cash**. The single assumption behind that figure is staffing: it requires resourcing appeals to work most recoverable denials, which is a hiring and workflow decision, not a modeling one.

### Prevention: the cheaper half of the fix

Recovering denials after the fact costs money every time. Preventing them is cheaper because it avoids both the write-off and the rework labor on the same claim. A workflow that verifies eligibility and manages authorizations well enough to eliminate 30% of front-end denials returns a **mid-six-figure annual benefit**, using the most conservative rework-cost assumption available. That is before counting the cash-flow gain from denials that never happen and therefore never age.

These are not competing proposals. Prevention shrinks next year's denied pool; appeals recover what this year's process already let through.

---

## What We Recommend, in Priority Order

Ranked by return per unit of effort, not by which problem looks largest on a chart.

1. **Build the Aetna authorization edit and open a payer-relations ticket this month.** One payer, one denial family, about 90% preventable. This is the highest-density preventable dollar in the entire dataset and the cheapest to fix.

2. **Stand up an authorization-focused appeals lane against the un-worked backlog within 60 days.** Roughly $4.8 million is appealable and un-worked, with authorization holding the largest share. Work it oldest-first, before timely-filing deadlines hit. A single specialized appeals analyst is the fastest cash-in-the-door move available.

3. **Launch front-end eligibility and authorization review on the surgical service lines this quarter.** Inpatient and outpatient surgery carry the denied-dollar weight because each case has a large allowed amount. Prevention effort is worth the most per claim here.

4. **Put a back-end eligibility sweep on the Emergency Department and stop trying to prevent ED eligibility denials up front.** The achievable win is retroactive coverage discovery.

5. **Protect routine follow-up on Medicare and BlueCross.** Their rates are fine; their volume is large. This is a guardrail, not a project.

---

## What This Analysis Does Not Cover

- **Clinical obtainability of authorizations.** The model flags a missing authorization as preventable, but cannot see whether the authorization was realistically obtainable in the time available, as with same-day emergency add-on procedures. Treat preventable dollars as an opportunity ceiling.
- **Overturn-rate drift.** Real appeal overturn rates move by payer and by quarter. The recovery estimate assumes a stable rate and should be revisited against live disposition data before headcount is committed.
- **Patient-responsibility collections.** Balances owed by patients are a separate problem with its own workflow and are outside the scope of this denial analysis.

---

## Recommended Next Steps

1. **Immediate:** Approve the Aetna authorization edit and the specialized appeals hire. Both have the strongest return and the least dependency on new data.
2. **Month 1 to 2:** Instrument the front-end workflow on the surgical lines and establish a baseline preventable-denial rate to measure against.
3. **Month 2 to 3:** Pull live appeal disposition data by payer to replace the modeled overturn rate with the facility's actual numbers.
4. **Quarterly:** Refresh the denial Pareto and payer scorecard, since payer rules and reason-code mixes shift throughout the year.

---

*Full methodology, reproducible code, and warehouse SQL are available in the project repository.*
*Contact: Jordan Shamukiga · [datascienceportfol.io/jordanshamu](https://datascienceportfol.io/jordanshamu)*
