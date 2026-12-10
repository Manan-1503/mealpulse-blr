import os
import sqlite3
import numpy as np
import pandas as pd

# Fixed seed so your numbers are 100% reproducible every time you run this script
RNG = np.random.default_rng(42)

RAW_DIR = os.path.join("data", "raw")
PROCESSED_DIR = os.path.join("data", "processed")
SCHEMA_PATH = os.path.join("sql", "01_schema.sql")
DB_PATH = os.path.join(PROCESSED_DIR, "mealpulse.db")

# Real Indian / Karnataka holidays between June 1 and Sept 30, 2026
PUBLIC_HOLIDAYS = {
    "2026-06-26",  # Muharram (approx.)
    "2026-08-15",  # Independence Day
    "2026-08-26",  # Festival mid-week dip
    "2026-09-14",  # Ganesh Chaturthi
}

# Meal menu pricing & ingredient/packaging cost structure (INR)
MEAL_SPECS = {
    "Standard":     {"one_off": 220.0, "sub": 195.0, "cogs": 72.0,  "pkg": 18.0},
    "High-Protein": {"one_off": 290.0, "sub": 260.0, "cogs": 98.0,  "pkg": 20.0},
    "Combo":        {"one_off": 360.0, "sub": 325.0, "cogs": 115.0, "pkg": 24.0},
}


def load_raw_api_data():
    print("[1/5] Loading live API CSVs from data/raw/...")
    kitchens = pd.read_csv(os.path.join(RAW_DIR, "kitchens.csv"))
    routes = pd.read_csv(os.path.join(RAW_DIR, "bengaluru_routes.csv"))
    weather = pd.read_csv(os.path.join(RAW_DIR, "bengaluru_weather_2026.csv"))
    weather["rain_category"] = weather["rain_category"].fillna("Dry").astype(str)
    print(f"  -> Loaded {len(kitchens)} kitchens, {len(routes)} routes, {len(weather):,} weather hours.")
    return kitchens, routes, weather


def generate_users(n_users=4200):
    print(f"[2/5] Generating {n_users:,} customers with 50/50 A/B test assignment...")
    # Kitchen demand share: Koramangala & Indiranagar busiest, Whitefield newer/smaller
    kitchen_ids = ["K1", "K2", "K3", "K4"]
    kitchen_probs = [0.27, 0.31, 0.23, 0.19]

    # Signup dates skewed toward first 90 days so users have time to repeat/subscribe
    signup_offsets = RNG.integers(0, 95, size=n_users)
    base_date = pd.Timestamp("2026-06-01")
    signup_dates = [(base_date + pd.Timedelta(days=int(d))).strftime("%Y-%m-%d") for d in signup_offsets]

    home_kitchens = RNG.choice(kitchen_ids, size=n_users, p=kitchen_probs)

    # HSR (K3) & Whitefield (K4) rely more heavily on high-commission aggregators
    channels = []
    for k in home_kitchens:
        agg_prob = 0.38 if k in ("K1", "K2") else 0.58
        channels.append("Aggregator" if RNG.random() < agg_prob else "Direct App")

    # Clean 50/50 randomized A/B split
    ab_groups = np.where(
        RNG.random(n_users) < 0.5,
        "Control_20Pct_Off",
        "Variant_Free_Sample",
    )

    users_df = pd.DataFrame({
        "user_id": [f"U{i:05d}" for i in range(1, n_users + 1)],
        "signup_date": signup_dates,
        "home_kitchen_id": home_kitchens,
        "acquisition_channel": channels,
        "ab_test_group": ab_groups,
    })
    return users_df


def generate_orders_and_funnel(users_df, routes_df, weather_df):
    print("[3/5] Simulating 4 months of orders, unit economics, rain SLAs, and funnel clicks...")

    # Fast lookup dictionaries
    routes_by_kitchen = {
        k: grp.to_dict("records") for k, grp in routes_df.groupby("kitchen_id")
    }
    weather_lookup = weather_df.set_index("weather_hour")[["rain_mm", "rain_category"]].to_dict("index")
    valid_hours = set(weather_lookup.keys())

    # Realistic mealtime hour distribution (lunch peak 12-14, dinner peak 19-21)
    meal_hours = [11, 12, 13, 14, 15, 18, 19, 20, 21, 22]
    hour_probs = [0.05, 0.17, 0.21, 0.10, 0.03, 0.05, 0.13, 0.14, 0.08, 0.04]

    end_date = pd.Timestamp("2026-09-30")
    orders_rows = []
    funnel_rows = []

    order_counter = 1
    session_counter = 1
    event_counter = 1

    meal_tiers = ["Standard", "High-Protein", "Combo"]
    tier_probs = [0.48, 0.34, 0.18]

    for user in users_df.itertuples(index=False):
        signup_ts = pd.Timestamp(user.signup_date)
        days_active = max(1, (end_date - signup_ts).days)
        k_id = user.home_kitchen_id
        k_routes = routes_by_kitchen[k_id]

        # Decide whether user converts to a Subscription after trying the service
        # Core A/B test effect: Free sample meal builds habit -> higher subscription conversion
        sub_prob = 0.25 if user.ab_test_group == "Variant_Free_Sample" else 0.14
        is_subscriber = RNG.random() < sub_prob

        # Number of orders this user places during the window
        if is_subscriber:
            max_orders = max(3, int(days_active * 0.22))
            n_orders = int(np.clip(RNG.poisson(lam=min(11, max_orders)), 3, 22))
        else:
            n_orders = int(np.clip(RNG.poisson(lam=1.8), 1, 6))

        # Generate sorted order day offsets from signup
        if n_orders == 1:
            day_offsets = [0]
        else:
            extra_days = sorted(RNG.integers(1, max(2, days_active + 1), size=n_orders - 1).tolist())
            day_offsets = [0] + extra_days

        first_order_delayed = False

        for idx, offset in enumerate(day_offsets):
            # If user's very first order was badly delayed (>45m), 45% chance they churn early
            if idx >= 1 and first_order_delayed and RNG.random() < 0.45:
                break

            order_date = signup_ts + pd.Timedelta(days=int(offset))
            if order_date > end_date:
                continue

            hour = int(RNG.choice(meal_hours, p=hour_probs))
            minute = int(RNG.integers(0, 60))
            second = int(RNG.integers(0, 60))
            order_ts = order_date + pd.Timedelta(hours=hour, minutes=minute, seconds=second)
            weather_hour_str = order_ts.strftime("%Y-%m-%d %H:00:00")

            if weather_hour_str not in valid_hours:
                continue

            w_info = weather_lookup[weather_hour_str]
            rain_cat = w_info["rain_category"]

            # Pick a delivery zone served by this kitchen
            route = k_routes[int(RNG.integers(0, len(k_routes)))]
            dist_km = float(route["road_distance_km"])
            base_travel = float(route["base_travel_mins"])

            # Order type & channel logic
            if idx == 0:
                order_type = "One-Off"
                # Variant free sample is redeemed on Direct App; Control matches acquisition channel
                order_channel = "Direct App" if user.ab_test_group == "Variant_Free_Sample" else user.acquisition_channel
            elif is_subscriber:
                order_type = "Subscription"
                order_channel = "Direct App"  # Subscriptions run exclusively on our owned app (0% commission)
            else:
                order_type = "One-Off"
                order_channel = user.acquisition_channel

            # Meal tier & gross value
            if idx == 0 and user.ab_test_group == "Variant_Free_Sample":
                meal_tier = "Standard"
            else:
                meal_tier = str(RNG.choice(meal_tiers, p=tier_probs))

            spec = MEAL_SPECS[meal_tier]
            gov = spec["sub"] if order_type == "Subscription" else spec["one_off"]

            # Discounts & delivery fee
            if idx == 0:
                if user.ab_test_group == "Variant_Free_Sample":
                    discount = gov            # 100% free sample meal on Order 1
                    delivery_fee = 0.0
                else:
                    discount = round(gov * 0.20, 2)  # Flat 20% off coupon
                    delivery_fee = 25.0 if gov < 299 else 0.0
            elif order_type == "Subscription":
                discount = 0.0
                delivery_fee = 0.0            # Free delivery perk for subscribers
            else:
                # Occasional aggregator promo burn
                discount = round(gov * 0.10, 2) if (order_channel == "Aggregator" and RNG.random() < 0.35) else 0.0
                base_fee = 25.0 if gov < 299 else 0.0
                delivery_fee = base_fee + (15.0 if rain_cat == "Heavy Rain" else 0.0)

            # Aggregator commission (24% on Swiggy/Zomato, 0% on Direct App)
            agg_comm = round(gov * 0.24, 2) if order_channel == "Aggregator" else 0.0

            # Variable costs: Food COGS, Packaging, and Distance+Rain Rider Payout
            food_cogs = spec["cogs"]
            packaging = spec["pkg"]
            rain_surge = 35.0 if rain_cat == "Heavy Rain" else (15.0 if rain_cat == "Light Rain" else 0.0)
            rider_payout = round(22.0 + (6.5 * dist_km) + rain_surge, 2)

            # Prep time & Delivery ETA (Peak hours + Rain + Longer distances slow everything down)
            is_peak = hour in (12, 13, 19, 20)
            prep_mins = 12.0 + (4.5 if is_peak else 0.0) + RNG.normal(0, 2.5)
            prep_mins = round(max(7.0, prep_mins), 1)

            rain_delay = 14.0 if rain_cat == "Heavy Rain" else (6.0 if rain_cat == "Light Rain" else 0.0)
            traffic_noise = RNG.normal(0, 3.0)
            eta_mins = round(max(14.0, prep_mins + base_travel + rain_delay + traffic_noise), 1)

            if idx == 0 and eta_mins > 45.0:
                first_order_delayed = True

            # Cancellation probability spikes when ETA > 45 mins or during heavy rain
            cancel_prob = 0.02
            if rain_cat == "Light Rain":
                cancel_prob += 0.03
            elif rain_cat == "Heavy Rain":
                cancel_prob += 0.11
            if eta_mins > 45.0:
                cancel_prob += 0.09
            is_canceled = 1 if RNG.random() < cancel_prob else 0

            # Contribution Margin (Net INR kept per order)
            if is_canceled == 0:
                cm = (gov - discount + delivery_fee) - agg_comm - food_cogs - packaging - rider_payout
            else:
                # Refunded order: food prepped & wasted + partial rider dispatch fee lost
                cm = -(food_cogs + packaging + (rider_payout * 0.40))
            cm = round(cm, 2)

            session_id = f"S{session_counter:06d}"
            order_id = f"O{order_counter:06d}"
            session_counter += 1
            order_counter += 1

            orders_rows.append({
                "order_id": order_id,
                "session_id": session_id,
                "user_id": user.user_id,
                "kitchen_id": k_id,
                "route_id": route["route_id"],
                "order_timestamp": order_ts.strftime("%Y-%m-%d %H:%M:%S"),
                "weather_hour": weather_hour_str,
                "order_channel": order_channel,
                "order_type": order_type,
                "meal_tier": meal_tier,
                "gross_order_value": gov,
                "discount_inr": discount,
                "delivery_fee_charged": delivery_fee,
                "aggregator_commission_inr": agg_comm,
                "food_cogs_inr": food_cogs,
                "packaging_cost_inr": packaging,
                "rider_payout_inr": rider_payout,
                "prep_time_mins": prep_mins,
                "delivery_eta_mins": eta_mins,
                "is_canceled": is_canceled,
                "contribution_margin_inr": cm,
            })

            # Log the full 5-step converted session in funnel_events
            step_offsets_sec = [-240, -180, -95, -40, 0]
            step_names = ["app_open", "menu_view", "add_to_cart", "checkout_start", "order_placed"]
            for s_name, s_off in zip(step_names, step_offsets_sec):
                ev_ts = (order_ts + pd.Timedelta(seconds=s_off)).strftime("%Y-%m-%d %H:%M:%S")
                funnel_rows.append({
                    "event_id": f"E{event_counter:07d}",
                    "session_id": session_id,
                    "user_id": user.user_id,
                    "kitchen_id": k_id,
                    "event_timestamp": ev_ts,
                    "event_name": s_name,
                    "order_intent": order_type,
                })
                event_counter += 1

    # Add realistic abandoned sessions (users who browse or abandon cart before ordering)
    n_abandoned = int(len(orders_rows) * 2.1)
    user_ids_arr = users_df["user_id"].values
    user_kitchen_arr = users_df["home_kitchen_id"].values
    n_u = len(users_df)

    # Drop-off stages: heavy drop at checkout_start (delivery fee/commitment friction)
    # 1 = app_open only, 2 = stopped at menu_view, 3 = stopped at add_to_cart, 4 = abandoned at checkout_start
    all_steps = ["app_open", "menu_view", "add_to_cart", "checkout_start"]
    base_start = pd.Timestamp("2026-06-01")

    for _ in range(n_abandoned):
        u_idx = int(RNG.integers(0, n_u))
        u_id = user_ids_arr[u_idx]
        k_id = user_kitchen_arr[u_idx]
        intent = "Subscription" if RNG.random() < 0.32 else "One-Off"

        # Subscription shoppers drop harder at checkout_start; One-Off shoppers browse more
        if intent == "Subscription":
            depth = int(RNG.choice([1, 2, 3, 4], p=[0.18, 0.24, 0.22, 0.36]))
        else:
            depth = int(RNG.choice([1, 2, 3, 4], p=[0.28, 0.30, 0.22, 0.20]))

        day_off = int(RNG.integers(0, 122))
        hr = int(RNG.choice(meal_hours, p=hour_probs))
        mn = int(RNG.integers(0, 60))
        start_ts = base_start + pd.Timedelta(days=day_off, hours=hr, minutes=mn)

        session_id = f"S{session_counter:06d}"
        session_counter += 1

        for step_idx in range(depth):
            ev_ts = (start_ts + pd.Timedelta(seconds=step_idx * 45)).strftime("%Y-%m-%d %H:%M:%S")
            funnel_rows.append({
                "event_id": f"E{event_counter:07d}",
                "session_id": session_id,
                "user_id": u_id,
                "kitchen_id": k_id,
                "event_timestamp": ev_ts,
                "event_name": all_steps[step_idx],
                "order_intent": intent,
            })
            event_counter += 1

    orders_df = pd.DataFrame(orders_rows)
    funnel_df = pd.DataFrame(funnel_rows)
    print(f"  -> Generated {len(orders_df):,} orders and {len(funnel_df):,} funnel events.")
    return orders_df, funnel_df


def generate_daily_kitchen_ops(kitchens_df, orders_df, weather_df):
    print("[4/5] Computing daily kitchen perishable wastage (cross-checked with orders & holidays)...")

    # Count actual delivered meals per kitchen per day
    delivered = orders_df[orders_df["is_canceled"] == 0].copy()
    delivered["ops_date"] = delivered["order_timestamp"].str.slice(0, 10)
    sold_counts = delivered.groupby(["ops_date", "kitchen_id"]).size().to_dict()

    # Check if each day had heavy lunch rain (causes unexpected office-order dips)
    w_copy = weather_df.copy()
    w_copy["ops_date"] = w_copy["weather_hour"].str.slice(0, 10)
    w_copy["hour"] = w_copy["weather_hour"].str.slice(11, 13).astype(int)
    lunch_rain_days = set(
        w_copy[(w_copy["hour"].between(11, 14)) & (w_copy["rain_category"] == "Heavy Rain")]["ops_date"]
    )

    all_dates = pd.date_range("2026-06-01", "2026-09-30", freq="D")
    ops_rows = []
    ops_counter = 1

    for dt in all_dates:
        d_str = dt.strftime("%Y-%m-%d")
        is_holiday = 1 if d_str in PUBLIC_HOLIDAYS else 0
        is_lunch_rain = d_str in lunch_rain_days

        for k_id in kitchens_df["kitchen_id"]:
            meals_sold = int(sold_counts.get((d_str, k_id), 0))

            # Normal wastage ~5-9%; spikes to 18-28% on public holidays & heavy-rain lunch days
            if is_holiday == 1:
                waste_pct = RNG.uniform(0.20, 0.30)
            elif is_lunch_rain:
                waste_pct = RNG.uniform(0.14, 0.22)
            else:
                waste_pct = RNG.uniform(0.05, 0.09)

            meals_wasted = max(2, int(round(meals_sold * waste_pct)))
            meals_prepped = meals_sold + meals_wasted
            wastage_cost = round(meals_wasted * 82.0, 2)  # Avg ingredient cost per wasted meal

            ops_rows.append({
                "ops_id": f"OPS{ops_counter:05d}",
                "ops_date": d_str,
                "kitchen_id": k_id,
                "is_holiday": is_holiday,
                "meals_prepped": meals_prepped,
                "meals_sold": meals_sold,
                "meals_wasted": meals_wasted,
                "wastage_cost_inr": wastage_cost,
            })
            ops_counter += 1

    ops_df = pd.DataFrame(ops_rows)
    print(f"  -> Generated {len(ops_df):,} daily kitchen ops records.")
    return ops_df


def build_sqlite_database(kitchens, routes, weather, users, funnel, orders, daily_ops):
    print(f"[5/5] Building relational SQLite database at {DB_PATH}...")
    os.makedirs(PROCESSED_DIR, exist_ok=True)

    # Remove old DB if re-running so table loads stay clean
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)

    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")

    # Run your schema blueprint from sql/01_schema.sql
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        conn.executescript(f.read())

    # Insert parent tables first, then child tables (respects foreign keys)
    tables_to_load = [
        ("kitchens", kitchens),
        ("zone_routes", routes),
        ("hourly_weather", weather),
        ("users", users),
        ("funnel_events", funnel),
        ("orders", orders),
        ("daily_kitchen_ops", daily_ops),
    ]

    for table_name, df in tables_to_load:
        df.to_sql(table_name, conn, if_exists="append", index=False)

    # Create indexes so Phase 3 SQL queries run in milliseconds
    conn.executescript("""
        CREATE INDEX idx_orders_kitchen ON orders(kitchen_id);
        CREATE INDEX idx_orders_weather ON orders(weather_hour);
        CREATE INDEX idx_orders_user ON orders(user_id);
        CREATE INDEX idx_funnel_session ON funnel_events(session_id);
        CREATE INDEX idx_funnel_event ON funnel_events(event_name);
    """)

    # Run automated data quality verification
    fk_errors = conn.execute("PRAGMA foreign_key_check;").fetchall()
    print("\n--- DATABASE VERIFICATION SUMMARY ---")
    for table_name, _ in tables_to_load:
        cnt = conn.execute(f"SELECT COUNT(*) FROM {table_name};").fetchone()[0]
        print(f"  {table_name:<20}: {cnt:>8,} rows")

    print(f"  Foreign Key Errors  : {len(fk_errors)}")
    conn.commit()
    conn.close()
    print(f"\nPhase 2 complete! Database saved to {DB_PATH}")


if __name__ == "__main__":
    kitchens_df, routes_df, weather_df = load_raw_api_data()
    users_df = generate_users(n_users=4200)
    orders_df, funnel_df = generate_orders_and_funnel(users_df, routes_df, weather_df)
    daily_ops_df = generate_daily_kitchen_ops(kitchens_df, orders_df, weather_df)
    build_sqlite_database(kitchens_df, routes_df, weather_df, users_df, funnel_df, orders_df, daily_ops_df)