-- ============================================================
-- MEALPULSE BLR: Relational Database Schema (SQLite)
-- ============================================================

-- 1. Cloud Kitchen Hubs (Fixed locations & monthly overhead)
CREATE TABLE IF NOT EXISTS kitchens (
    kitchen_id TEXT PRIMARY KEY,
    kitchen_name TEXT NOT NULL,
    area TEXT NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    monthly_fixed_cost_inr REAL NOT NULL,   -- Rent, kitchen staff, utilities
    max_hourly_capacity INTEGER NOT NULL    -- Max meals/hr before prep delays spike
);

-- 2. Delivery Routes (Populated via OSRM Routing REST API)
CREATE TABLE IF NOT EXISTS zone_routes (
    route_id TEXT PRIMARY KEY,
    kitchen_id TEXT NOT NULL,
    zone_name TEXT NOT NULL,
    zone_lat REAL NOT NULL,
    zone_lon REAL NOT NULL,
    road_distance_km REAL NOT NULL,
    base_travel_mins REAL NOT NULL,
    data_source TEXT NOT NULL,              -- 'OSRM_API' or 'FALLBACK'
    FOREIGN KEY (kitchen_id) REFERENCES kitchens(kitchen_id)
);

-- 3. Real Hourly Bengaluru Weather (Populated via Open-Meteo REST API)
CREATE TABLE IF NOT EXISTS hourly_weather (
    weather_hour TEXT PRIMARY KEY,          -- Format: 'YYYY-MM-DD HH:00:00'
    temperature_c REAL,
    rain_mm REAL NOT NULL,
    weather_code INTEGER,
    rain_category TEXT NOT NULL             -- 'Dry', 'Light Rain', 'Heavy Rain'
);

-- 4. Customers & A/B Experiment Assignment
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    signup_date TEXT NOT NULL,
    home_kitchen_id TEXT NOT NULL,
    acquisition_channel TEXT NOT NULL,      -- 'Direct App' or 'Aggregator'
    ab_test_group TEXT NOT NULL,            -- 'Control_20Pct_Off' or 'Variant_Free_Sample'
    FOREIGN KEY (home_kitchen_id) REFERENCES kitchens(kitchen_id)
);

-- 5. Product Funnel Telemetry (Every click inside the app)
CREATE TABLE IF NOT EXISTS funnel_events (
    event_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    kitchen_id TEXT NOT NULL,
    event_timestamp TEXT NOT NULL,
    event_name TEXT NOT NULL,               -- 'app_open','menu_view','add_to_cart','checkout_start','order_placed'
    order_intent TEXT NOT NULL,             -- 'One-Off' or 'Subscription'
    FOREIGN KEY (user_id) REFERENCES users(user_id),
    FOREIGN KEY (kitchen_id) REFERENCES kitchens(kitchen_id)
);

-- 6. Order-Level Unit Economics & Delivery SLAs
CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    kitchen_id TEXT NOT NULL,
    route_id TEXT NOT NULL,
    order_timestamp TEXT NOT NULL,
    weather_hour TEXT NOT NULL,
    order_channel TEXT NOT NULL,            -- 'Direct App' (0% comm) vs 'Aggregator' (24% comm)
    order_type TEXT NOT NULL,               -- 'One-Off' vs 'Subscription'
    meal_tier TEXT NOT NULL,                -- 'Standard', 'High-Protein', 'Combo'
    gross_order_value REAL NOT NULL,
    discount_inr REAL NOT NULL,
    delivery_fee_charged REAL NOT NULL,
    aggregator_commission_inr REAL NOT NULL,
    food_cogs_inr REAL NOT NULL,            -- Ingredient cost
    packaging_cost_inr REAL NOT NULL,
    rider_payout_inr REAL NOT NULL,         -- Base + per-km + rain surge
    prep_time_mins REAL NOT NULL,
    delivery_eta_mins REAL NOT NULL,
    is_canceled INTEGER NOT NULL,           -- 0 = Delivered, 1 = Canceled
    contribution_margin_inr REAL NOT NULL,  -- Net ₹ kept after all variable costs
    FOREIGN KEY (user_id) REFERENCES users(user_id),
    FOREIGN KEY (kitchen_id) REFERENCES kitchens(kitchen_id),
    FOREIGN KEY (route_id) REFERENCES zone_routes(route_id),
    FOREIGN KEY (weather_hour) REFERENCES hourly_weather(weather_hour)
);

-- 7. Daily Kitchen Perishable Wastage
CREATE TABLE IF NOT EXISTS daily_kitchen_ops (
    ops_id TEXT PRIMARY KEY,
    ops_date TEXT NOT NULL,
    kitchen_id TEXT NOT NULL,
    is_holiday INTEGER NOT NULL,            -- 1 = Public holiday (office lunch drop)
    meals_prepped INTEGER NOT NULL,
    meals_sold INTEGER NOT NULL,
    meals_wasted INTEGER NOT NULL,
    wastage_cost_inr REAL NOT NULL,
    FOREIGN KEY (kitchen_id) REFERENCES kitchens(kitchen_id)
);