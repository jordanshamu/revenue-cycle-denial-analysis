-- ============================================================================
-- denial_queries.sql
-- Revenue-cycle denial analysis, warehouse edition
-- Author: Jordan Shamukiga
--
-- These are the queries behind the notebook, written the way I'd run them
-- against a claims warehouse rather than in pandas. They assume a claim-line
-- fact table joined to a remittance/adjustment table carrying CARC codes, plus
-- a small CARC dimension that tags each code with its category and the
-- preventable / recoverable flags. Written in reasonably portable SQL; the
-- date math and a couple of functions may need a dialect tweak (noted inline).
--
-- Assumed schema
--   claim              (claim_id, patient_id, payer_id, service_line,
--                       service_date, submission_date, remit_date,
--                       billed_amount, allowed_amount, paid_amount, claim_status)
--   claim_adjustment   (claim_id, carc_code, group_code)       -- 835 CARC lines
--   payer              (payer_id, payer_name, payer_type)
--   carc_dim           (carc_code, category, is_denial,
--                       preventable, recoverable)
-- ============================================================================


-- ----------------------------------------------------------------------------
-- 0. The one rule everything depends on.
--    A claim is denied only when BOTH hold:
--      * claim_status is 'Denied' or 'Recovered', and
--      * it carries at least one CARC where carc_dim.is_denial = TRUE
--        (so not just CO-45 contractual or PR-* patient responsibility).
--    Rows where the two disagree (e.g. status 'Denied' with only CO-45) are
--    not counted as denials; they are counted here as a data-quality issue.
--    Every query below repeats this claim_denial CTE so each runs standalone.
-- ----------------------------------------------------------------------------
WITH claim_denial AS (
    SELECT c.claim_id,
           CASE WHEN c.claim_status IN ('Denied', 'Recovered') THEN 1 ELSE 0 END AS status_denied,
           MAX(CASE WHEN d.is_denial = TRUE THEN 1 ELSE 0 END)                   AS code_denied
    FROM   claim c
    LEFT   JOIN claim_adjustment ca ON ca.claim_id = c.claim_id
    LEFT   JOIN carc_dim d          ON d.carc_code = ca.carc_code
    GROUP  BY c.claim_id, c.claim_status
)
SELECT SUM(CASE WHEN status_denied = 1 AND code_denied = 1 THEN 1 ELSE 0 END) AS true_denied_claims,
       SUM(CASE WHEN status_denied = 1 AND code_denied = 0 THEN 1 ELSE 0 END) AS conflict_status_denied_code_not,
       SUM(CASE WHEN status_denied = 0 AND code_denied = 1 THEN 1 ELSE 0 END) AS conflict_code_denied_status_not
FROM   claim_denial;


-- ----------------------------------------------------------------------------
-- 1. Headline KPIs on adjudicated third-party claims.
--    Denial rate, clean-claim rate, net collection rate, avg days to remit.
--    Days to remit is submission to remittance for every claim, paid or
--    denied. It is a turnaround measure, not days in A/R.
--    Self-pay is excluded because it has no third-party denial concept.
-- ----------------------------------------------------------------------------
WITH claim_denial AS (
    SELECT c.claim_id,
           CASE WHEN c.claim_status IN ('Denied', 'Recovered')
                 AND MAX(CASE WHEN d.is_denial = TRUE THEN 1 ELSE 0 END) = 1
                THEN 1 ELSE 0 END                                  AS is_denied
    FROM   claim c
    LEFT   JOIN claim_adjustment ca ON ca.claim_id = c.claim_id
    LEFT   JOIN carc_dim d          ON d.carc_code = ca.carc_code
    GROUP  BY c.claim_id, c.claim_status
),
base AS (
    SELECT c.claim_id,
           c.allowed_amount,
           c.paid_amount,
           (c.remit_date - c.submission_date)              AS days_to_remit,  -- DATEDIFF() on SQL Server/MySQL
           cd.is_denied,
           CASE WHEN c.claim_status = 'Paid'  THEN 1 ELSE 0 END AS is_clean
    FROM   claim c
    JOIN   payer p         ON p.payer_id  = c.payer_id
    JOIN   claim_denial cd ON cd.claim_id = c.claim_id
    WHERE  p.payer_type <> 'Self-Pay'
)
SELECT
    COUNT(*)                                                   AS claims,
    ROUND(100.0 * SUM(is_denied) / COUNT(*), 2)               AS denial_rate_pct,
    ROUND(100.0 * SUM(is_clean)  / COUNT(*), 2)               AS clean_claim_rate_pct,
    ROUND(100.0 * SUM(paid_amount) / NULLIF(SUM(allowed_amount), 0), 2)
                                                              AS net_collection_rate_pct,
    ROUND(AVG(days_to_remit), 1)                              AS avg_days_to_remit
FROM base;


-- ----------------------------------------------------------------------------
-- 2. Denied-dollar Pareto by reason code.
--    Rank reasons by denied ALLOWED dollars (not billed, not frequency) and
--    carry a running cumulative share so you can see how few codes own ~80%.
--    The preventable flag rides along to drive the recommendation.
-- ----------------------------------------------------------------------------
WITH denied_lines AS (
    SELECT c.claim_id,
           ca.carc_code,
           d.category,
           d.preventable,
           c.allowed_amount
    FROM   claim c
    JOIN   payer p           ON p.payer_id  = c.payer_id
    JOIN   claim_adjustment ca ON ca.claim_id = c.claim_id
    JOIN   carc_dim d        ON d.carc_code = ca.carc_code
    WHERE  p.payer_type <> 'Self-Pay'
      AND  c.claim_status IN ('Denied', 'Recovered')
      AND  d.is_denial = TRUE
),
by_code AS (
    SELECT carc_code,
           MAX(category)   AS category,
           MAX(CAST(preventable AS INT)) AS preventable,
           COUNT(*)        AS denied_claims,
           SUM(allowed_amount) AS denied_dollars
    FROM   denied_lines
    GROUP  BY carc_code
)
SELECT carc_code,
       category,
       preventable,
       denied_claims,
       denied_dollars,
       ROUND(100.0 * denied_dollars / SUM(denied_dollars) OVER (), 1) AS pct_of_denied,
       ROUND(100.0 * SUM(denied_dollars) OVER (ORDER BY denied_dollars DESC)
                   / SUM(denied_dollars) OVER (), 1)                    AS cum_pct
FROM   by_code
ORDER  BY denied_dollars DESC;


-- ----------------------------------------------------------------------------
-- 3. Payer scorecard.
--    Denial rate, avg days to remit, net collection rate, and the share of each
--    payer's denials that were preventable up front. The preventable share is
--    what turns "Aetna is bad" into "Aetna's denials are an authorization-edit
--    problem we can fix," so it's the column that earns its place here.
-- ----------------------------------------------------------------------------
WITH denied_claims AS (
    SELECT c.claim_id,
           MAX(CAST(d.preventable AS INT)) AS preventable_flag
    FROM   claim c
    JOIN   claim_adjustment ca ON ca.claim_id = c.claim_id
    JOIN   carc_dim d          ON d.carc_code = ca.carc_code
    WHERE  c.claim_status IN ('Denied', 'Recovered')
      AND  d.is_denial = TRUE
    GROUP  BY c.claim_id
)
SELECT p.payer_name,
       COUNT(*)                                                     AS claims,
       ROUND(100.0 * COUNT(dc.claim_id) / COUNT(*), 1)             AS denial_rate_pct,
       ROUND(AVG(c.remit_date - c.submission_date), 1)            AS avg_days_to_remit,
       ROUND(100.0 * SUM(c.paid_amount) / NULLIF(SUM(c.allowed_amount), 0), 1)
                                                                   AS net_collection_rate_pct,
       ROUND(100.0 * SUM(COALESCE(dc.preventable_flag, 0))
                   / NULLIF(COUNT(dc.claim_id), 0), 0)             AS pct_denials_preventable
FROM   claim c
JOIN   payer p            ON p.payer_id  = c.payer_id
LEFT   JOIN denied_claims dc ON dc.claim_id = c.claim_id
WHERE  p.payer_type <> 'Self-Pay'
GROUP  BY p.payer_name
ORDER  BY denial_rate_pct DESC;


-- ----------------------------------------------------------------------------
-- 4a. Time to remittance, denied vs not denied.
--     Allowed dollars for every remitted claim, paid or denied, bucketed by
--     days from submission to remittance. This is a turnaround view, not an
--     A/R balance: fully paid claims count at full allowed value.
-- ----------------------------------------------------------------------------
WITH denied_claims AS (
    SELECT DISTINCT c.claim_id
    FROM   claim c
    JOIN   claim_adjustment ca ON ca.claim_id = c.claim_id
    JOIN   carc_dim d          ON d.carc_code = ca.carc_code
    WHERE  c.claim_status IN ('Denied', 'Recovered')
      AND  d.is_denial = TRUE
),
remitted AS (
    SELECT c.allowed_amount,
           CASE WHEN dc.claim_id IS NOT NULL THEN 'Denied' ELSE 'Not denied' END AS status_group,
           (c.remit_date - c.submission_date)                                     AS days_to_remit
    FROM   claim c
    JOIN   payer p ON p.payer_id = c.payer_id
    LEFT   JOIN denied_claims dc ON dc.claim_id = c.claim_id
    WHERE  p.payer_type <> 'Self-Pay'
      AND  c.remit_date IS NOT NULL
)
SELECT CASE
           WHEN days_to_remit <=  30 THEN '0-30'
           WHEN days_to_remit <=  60 THEN '31-60'
           WHEN days_to_remit <=  90 THEN '61-90'
           WHEN days_to_remit <= 120 THEN '91-120'
           ELSE '120+'
       END                                              AS remit_bucket,
       SUM(CASE WHEN status_group = 'Not denied' THEN allowed_amount ELSE 0 END) AS not_denied_dollars,
       SUM(CASE WHEN status_group = 'Denied'     THEN allowed_amount ELSE 0 END) AS denied_dollars
FROM   remitted
GROUP  BY 1
ORDER  BY MIN(days_to_remit);


-- ----------------------------------------------------------------------------
-- 4b. Open A/R at a stated as-of date.
--     Open balance = allowed - paid to date, for claims submitted on or
--     before the as-of date. Payment counts only if remitted by then, so a
--     claim paid in full adds $0. Aged from submission to the as-of date.
--     Without write-off / appeal-close dates, denied balances stay open once
--     posted; join to your adjustment history to close them out.
-- ----------------------------------------------------------------------------
WITH params AS (
    SELECT DATE '2024-12-31' AS as_of
),
balances AS (
    SELECT c.claim_id,
           (p2.as_of - c.submission_date)                         AS age_days,
           c.allowed_amount
             - CASE WHEN c.remit_date <= p2.as_of THEN c.paid_amount ELSE 0 END
                                                                  AS open_balance
    FROM   claim c
    JOIN   payer p   ON p.payer_id = c.payer_id
    CROSS  JOIN params p2
    WHERE  p.payer_type <> 'Self-Pay'
      AND  c.submission_date <= p2.as_of
)
SELECT CASE
           WHEN age_days <=  30 THEN '0-30'
           WHEN age_days <=  60 THEN '31-60'
           WHEN age_days <=  90 THEN '61-90'
           WHEN age_days <= 120 THEN '91-120'
           ELSE '120+'
       END                     AS age_bucket,
       COUNT(*)                AS open_claims,
       SUM(open_balance)       AS open_balance
FROM   balances
WHERE  open_balance > 0
GROUP  BY 1
ORDER  BY MIN(age_days);


-- ----------------------------------------------------------------------------
-- 5. Appeal recovery backlog.
--    Among recoverable denials, how much has been recovered vs. how much is
--    sitting un-worked. The un-worked pool is the defensible "money left on the
--    table" figure. Assumes an appeal_status column on the claim; if appeals
--    live in a separate work-queue table, join to it instead.
-- ----------------------------------------------------------------------------
WITH recoverable AS (
    SELECT c.claim_id,
           d.category,
           c.allowed_amount,
           c.appeal_status
    FROM   claim c
    JOIN   claim_adjustment ca ON ca.claim_id = c.claim_id
    JOIN   carc_dim d          ON d.carc_code = ca.carc_code
    WHERE  c.claim_status IN ('Denied', 'Recovered')
      AND  d.is_denial = TRUE
      AND  d.recoverable = TRUE
)
SELECT category,
       COUNT(*)                                                          AS recoverable_claims,
       SUM(allowed_amount)                                               AS recoverable_dollars,
       SUM(CASE WHEN appeal_status = 'Not Worked'
                THEN allowed_amount ELSE 0 END)                          AS not_worked_dollars,
       -- Incremental capture if we work 85% of the un-worked pool at a 56%
       -- overturn rate. Tune both to your own disposition history.
       ROUND(SUM(CASE WHEN appeal_status = 'Not Worked'
                      THEN allowed_amount ELSE 0 END) * 0.85 * 0.56, 0)  AS incremental_cash_at_target
FROM   recoverable
GROUP  BY category
ORDER  BY not_worked_dollars DESC;
