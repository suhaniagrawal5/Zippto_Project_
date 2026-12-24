-- ============================================================
-- Zippto Night Owl: Complete SQL Analysis (PostgreSQL / DuckDB)
-- Covers M1 (Data Quality), M2 (Unit Economics), M3 (12 Qs), M4 (Experiment)
-- ============================================================

-- STEP 1: Clean & standardize orders (M1)
CREATE OR REPLACE VIEW orders_cleaned AS
WITH deduped AS (
    SELECT
        order_id,
        customer_id,
        store_id,
        rider_id,
        CASE LOWER(TRIM(city))
            WHEN 'bengaluru' THEN 'Bengaluru'
            WHEN 'bangalore' THEN 'Bengaluru'
            WHEN 'blr'       THEN 'Bengaluru'
            WHEN 'mumbai'    THEN 'Mumbai'
            WHEN 'bombay'    THEN 'Mumbai'
            WHEN 'gurugram'  THEN 'Gurugram'
            WHEN 'gurgaon'   THEN 'Gurugram'
            WHEN 'hyderabad' THEN 'Hyderabad'
            WHEN 'hyd'       THEN 'Hyderabad'
            ELSE TRIM(city)
        END AS city_clean,
        CASE
            WHEN created_at LIKE '%Z'
                THEN (CAST(REPLACE(created_at, 'Z', '') AS TIMESTAMP) + INTERVAL '5 hours 30 minutes')
            ELSE CAST(created_at AS TIMESTAMP)
        END AS created_at_ist,
        source_system,
        status,
        gmv,
        discount,
        delivery_fee,
        promo_code,
        promised_minutes,
        delivered_minutes,
        is_test,
        ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY created_at) AS rn
    FROM orders
    WHERE is_test = FALSE
      AND status = 'DELIVERED'
)
SELECT *
FROM deduped
WHERE rn = 1;

-- Q1: Total delivered orders after cleaning (all 16 weeks)
SELECT COUNT(*) AS q1_cleaned_delivered_orders
FROM orders_cleaned;

-- Q2: Net GMV by city since launch (ranked)
SELECT
    city_clean,
    ROUND(SUM(gmv), 2) AS net_gmv
FROM orders_cleaned
WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
GROUP BY city_clean
ORDER BY net_gmv DESC;

-- Q3: Share of orders since launch that are night orders (00:00-04:00 IST)
SELECT
    ROUND(100.0 * SUM(CASE WHEN EXTRACT(HOUR FROM created_at_ist) IN (0,1,2,3) THEN 1 ELSE 0 END) / COUNT(*), 2) AS q3_night_share_pct
FROM orders_cleaned
WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00';

-- Q4: Average Order Value (GMV) of night vs day orders since launch
SELECT
    CASE WHEN EXTRACT(HOUR FROM created_at_ist) IN (0,1,2,3) THEN 'Night' ELSE 'Day' END AS period,
    ROUND(AVG(gmv), 2) AS avg_order_value
FROM orders_cleaned
WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
GROUP BY 1;

-- Q5: On-time % (delivered_minutes <= promised_minutes) night vs day since launch
SELECT
    CASE WHEN EXTRACT(HOUR FROM created_at_ist) IN (0,1,2,3) THEN 'Night' ELSE 'Day' END AS period,
    ROUND(100.0 * AVG(CASE WHEN delivered_minutes <= promised_minutes THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
FROM orders_cleaned
WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
GROUP BY 1;

-- Q6 & Q7: Contribution Margin per order (Night vs Day, and Night by City)
-- Note: Night store fixed cost = 16 night-enabled stores * 56 nights * 2300 INR = 2,060,800 INR
WITH order_econ AS (
    SELECT
        o.order_id,
        o.city_clean,
        CASE WHEN EXTRACT(HOUR FROM o.created_at_ist) IN (0,1,2,3) THEN 'Night' ELSE 'Day' END AS period,
        0.22 * (o.gmv - o.discount) + o.delivery_fee AS net_revenue,
        c.rider_cost_per_order,
        7.0 AS packaging_cost
    FROM orders_cleaned o
    LEFT JOIN cost_rider_by_hour c
      ON EXTRACT(HOUR FROM o.created_at_ist) = c.hour
    WHERE o.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
)
SELECT
    period,
    COUNT(*) AS orders,
    ROUND(AVG(net_revenue - rider_cost_per_order - packaging_cost), 2) AS variable_cm_per_order
FROM order_econ
GROUP BY period;

-- Q8: Night repeat rate (% of night customers with >= 2 night orders since launch)
WITH cust_night AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM orders_cleaned
    WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
      AND EXTRACT(HOUR FROM created_at_ist) IN (0,1,2,3)
    GROUP BY customer_id
)
SELECT
    ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS q8_night_repeat_rate_pct
FROM cust_night;

-- Q9: Refund rate (refunded GMV as % of GMV)
SELECT
    COUNT(*) AS total_refund_rows,
    ROUND(SUM(ABS(gmv)), 2) AS total_refund_gmv
FROM orders
WHERE status = 'REFUNDED' AND is_test = FALSE;

-- Q10: Duplicate delivered order rows removed
SELECT COUNT(*) - COUNT(DISTINCT order_id) AS q10_duplicate_delivered_rows
FROM orders
WHERE status = 'DELIVERED' AND is_test = FALSE;

-- Q11: Raw rows with UTC timestamps
SELECT COUNT(*) AS q11_utc_timestamp_rows
FROM orders
WHERE created_at LIKE '%Z';

-- Q12: Experiment readout (night orders per assigned user & % lift)
WITH night_by_user AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM orders_cleaned
    WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
      AND EXTRACT(HOUR FROM created_at_ist) IN (0,1,2,3)
    GROUP BY customer_id
)
SELECT
    e.experiment_group,
    COUNT(*) AS assigned_users,
    ROUND(AVG(COALESCE(n.night_orders, 0)), 4) AS night_orders_per_user
FROM experiment_assignment e
LEFT JOIN night_by_user n
  ON e.customer_id = n.customer_id
GROUP BY e.experiment_group;
