-- QUERY: 01_channel_unit_economics
-- Diagnoses per-order profitability across Direct App vs. Aggregator and One-Off vs. Subscription
SELECT
    order_channel,
    order_type,
    COUNT(*) AS total_orders,
    SUM(is_canceled) AS canceled_orders,
    ROUND(100.0 * SUM(is_canceled) / COUNT(*), 2) AS cancel_rate_pct,
    ROUND(AVG(gross_order_value), 2) AS avg_gov_inr,
    ROUND(AVG(discount_inr), 2) AS avg_discount_inr,
    ROUND(AVG(aggregator_commission_inr), 2) AS avg_comm_inr,
    ROUND(AVG(rider_payout_inr), 2) AS avg_rider_inr,
    ROUND(AVG(contribution_margin_inr), 2) AS avg_cm_inr,
    ROUND(SUM(contribution_margin_inr), 0) AS total_cm_inr,
    ROUND(100.0 * SUM(CASE WHEN contribution_margin_inr < 0 THEN 1 ELSE 0 END) / COUNT(*), 2) AS pct_loss_making
FROM orders
GROUP BY order_channel, order_type
ORDER BY avg_cm_inr DESC;


-- QUERY: 02_kitchen_pnl_breakeven
-- Full 4-month P&L per kitchen using separate CTEs to prevent JOIN fan-out duplication
WITH order_agg AS (
    SELECT
        kitchen_id,
        COUNT(*) AS total_orders,
        SUM(CASE WHEN is_canceled = 0 THEN 1 ELSE 0 END) AS delivered_orders,
        ROUND(SUM(CASE WHEN is_canceled = 0 THEN gross_order_value ELSE 0 END), 0) AS gross_rev_inr,
        ROUND(SUM(contribution_margin_inr), 0) AS total_cm_inr,
        ROUND(AVG(contribution_margin_inr), 2) AS avg_cm_per_order
    FROM orders
    GROUP BY kitchen_id
),
wastage_agg AS (
    SELECT
        kitchen_id,
        SUM(meals_wasted) AS total_meals_wasted,
        ROUND(SUM(wastage_cost_inr), 0) AS total_wastage_inr
    FROM daily_kitchen_ops
    GROUP BY kitchen_id
)
SELECT
    k.kitchen_id,
    k.area,
    o.total_orders,
    o.gross_rev_inr,
    o.avg_cm_per_order,
    o.total_cm_inr,
    w.total_wastage_inr,
    ROUND(k.monthly_fixed_cost_inr * 4, 0) AS fixed_cost_4m_inr,
    ROUND(o.total_cm_inr - w.total_wastage_inr - (k.monthly_fixed_cost_inr * 4), 0) AS net_profit_4m_inr,
    ROUND(o.total_orders / 4.0, 0) AS avg_monthly_orders,
    ROUND(k.monthly_fixed_cost_inr / NULLIF(o.avg_cm_per_order, 0), 0) AS monthly_breakeven_orders
FROM kitchens k
JOIN order_agg o ON k.kitchen_id = o.kitchen_id
JOIN wastage_agg w ON k.kitchen_id = w.kitchen_id
ORDER BY net_profit_4m_inr DESC;


-- QUERY: 03_route_distance_margins
-- Audits real OSRM road distances against rider payouts and order margins
SELECT
    k.area AS kitchen_area,
    zr.zone_name,
    zr.road_distance_km,
    COUNT(o.order_id) AS total_orders,
    ROUND(AVG(o.rider_payout_inr), 2) AS avg_rider_inr,
    ROUND(AVG(o.delivery_eta_mins), 1) AS avg_eta_mins,
    ROUND(AVG(o.contribution_margin_inr), 2) AS avg_cm_inr,
    ROUND(100.0 * SUM(CASE WHEN o.contribution_margin_inr < 0 THEN 1 ELSE 0 END) / COUNT(*), 2) AS pct_loss_making
FROM orders o
JOIN zone_routes zr ON o.route_id = zr.route_id
JOIN kitchens k ON o.kitchen_id = k.kitchen_id
GROUP BY k.area, zr.zone_name, zr.road_distance_km
ORDER BY zr.road_distance_km DESC;


-- QUERY: 04_weather_rain_sla_impact
-- Joins orders with real 2026 Bengaluru Open-Meteo rainfall to quantify monsoon margin burn
SELECT
    w.rain_category,
    COUNT(o.order_id) AS total_orders,
    ROUND(AVG(o.prep_time_mins), 1) AS avg_prep_mins,
    ROUND(AVG(o.delivery_eta_mins), 1) AS avg_eta_mins,
    ROUND(100.0 * SUM(o.is_canceled) / COUNT(*), 2) AS cancel_rate_pct,
    ROUND(AVG(o.rider_payout_inr), 2) AS avg_rider_inr,
    ROUND(AVG(o.contribution_margin_inr), 2) AS avg_cm_inr,
    ROUND(SUM(o.contribution_margin_inr), 0) AS total_cm_inr
FROM orders o
JOIN hourly_weather w ON o.weather_hour = w.weather_hour
GROUP BY w.rain_category
ORDER BY CASE w.rain_category
    WHEN 'Dry' THEN 1
    WHEN 'Light Rain' THEN 2
    WHEN 'Heavy Rain' THEN 3
    ELSE 4
END;


-- QUERY: 05_product_funnel_conversion
-- Uses CTE + Window Functions (LAG & FIRST_VALUE) to calculate step-by-step funnel drop-offs
WITH stage_counts AS (
    SELECT
        order_intent,
        event_name,
        CASE event_name
            WHEN 'app_open' THEN 1
            WHEN 'menu_view' THEN 2
            WHEN 'add_to_cart' THEN 3
            WHEN 'checkout_start' THEN 4
            WHEN 'order_placed' THEN 5
        END AS stage_order,
        COUNT(DISTINCT session_id) AS sessions
    FROM funnel_events
    GROUP BY order_intent, event_name
)
SELECT
    order_intent,
    stage_order,
    event_name,
    sessions,
    ROUND(
        100.0 * sessions / LAG(sessions, 1, sessions) OVER (
            PARTITION BY order_intent ORDER BY stage_order
        ),
        2
    ) AS step_conv_pct,
    ROUND(
        100.0 * sessions / FIRST_VALUE(sessions) OVER (
            PARTITION BY order_intent ORDER BY stage_order
        ),
        2
    ) AS overall_conv_pct
FROM stage_counts
ORDER BY order_intent, stage_order;


-- QUERY: 06_first_order_eta_retention
-- Uses ROW_NUMBER() window function to test if a slow first delivery kills repeat orders & LTV
WITH ranked_orders AS (
    SELECT
        user_id,
        delivery_eta_mins,
        ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY order_timestamp ASC) AS order_rank
    FROM orders
),
user_lifetime AS (
    SELECT
        user_id,
        COUNT(*) AS total_orders,
        ROUND(SUM(contribution_margin_inr), 2) AS user_ltv_cm,
        MAX(CASE WHEN order_type = 'Subscription' THEN 1 ELSE 0 END) AS is_subscriber
    FROM orders
    GROUP BY user_id
)
SELECT
    CASE
        WHEN r.delivery_eta_mins <= 35 THEN '1. <=35 mins (Fast)'
        WHEN r.delivery_eta_mins <= 45 THEN '2. 36-45 mins (Moderate)'
        ELSE '3. >45 mins (Delayed)'
    END AS first_order_eta_bucket,
    COUNT(*) AS users_count,
    ROUND(100.0 * SUM(CASE WHEN u.total_orders > 1 THEN 1 ELSE 0 END) / COUNT(*), 2) AS repeat_user_pct,
    ROUND(100.0 * SUM(u.is_subscriber) / COUNT(*), 2) AS sub_conv_pct,
    ROUND(AVG(u.total_orders), 2) AS avg_orders_per_user,
    ROUND(AVG(u.user_ltv_cm), 2) AS avg_ltv_cm_inr
FROM ranked_orders r
JOIN user_lifetime u ON r.user_id = u.user_id
WHERE r.order_rank = 1
GROUP BY first_order_eta_bucket
ORDER BY first_order_eta_bucket;


-- QUERY: 07_kitchen_wastage_holidays
-- Compares perishable food wastage on normal working days vs. public holidays
SELECT
    CASE WHEN is_holiday = 1 THEN 'Public Holiday' ELSE 'Normal Day' END AS day_type,
    COUNT(*) AS kitchen_days,
    ROUND(AVG(meals_prepped), 1) AS avg_prepped_day,
    ROUND(AVG(meals_sold), 1) AS avg_sold_day,
    ROUND(AVG(meals_wasted), 1) AS avg_wasted_day,
    ROUND(100.0 * SUM(meals_wasted) / SUM(meals_prepped), 2) AS wastage_rate_pct,
    ROUND(SUM(wastage_cost_inr), 0) AS total_wastage_cost_inr
FROM daily_kitchen_ops
GROUP BY is_holiday
ORDER BY is_holiday ASC;