# MealPulse BLR — Product Event Tracking & Experimentation Spec

**Owner:** Analytics & Product Operations  
**Scope:** Mobile App (Direct App) Funnel, Experiment Assignment, Delivery SLA & Unit Economics Telemetry  
**Target Warehouse:** `mealpulse.db` (`funnel_events`, `orders`, `users`, `daily_kitchen_ops`)

---

## 1. Core Funnel Event Taxonomy (`funnel_events`)

All client-side events emit a persistent `session_id` (UUID regenerated after 30 mins inactivity), `user_id`, `kitchen_id` (resolved from user geo-pin), timestamp, and `order_intent` (`One-Off` | `Subscription`).

| Step | Event Name | Trigger Condition | Required Properties | Primary KPI Powered |
| :--- | :--- | :--- | :--- | :--- |
| 1 | `app_open` | App foregrounded on valid BLR serviceable pin | `platform`, `app_version`, `ab_test_group` | Top-of-funnel sessions |
| 2 | `menu_view` | Meal catalog rendered (>1s viewport dwell) | `meal_tiers_shown`, `rain_banner_active` | Browse engagement rate |
| 3 | `add_to_cart` | User adds Standard / High-Protein / Combo item | `meal_tier`, `unit_price_inr`, `order_intent` | Cart initiation rate |
| 4 | `checkout_start` | User lands on checkout summary screen | `delivery_fee_inr`, `surge_fee_inr`, `eta_shown_mins`, `promo_code` | Checkout drop-off diagnosis |
| 5 | `order_placed` | Payment authorized & kitchen ticket created | `order_id`, `gov_inr`, `discount_inr`, `payment_method` | End-to-end conversion |

---

## 2. Experiment Instrumentation Standards (`ab_test_group`)

* **Randomization Unit:** `user_id` hashed deterministically at signup (`MD5(user_id + salt) % 100 < 50`) to prevent cross-device contamination.
* **Exposure Logging:** Assignment written immutably to `users.ab_test_group` on first `app_open`.
* **Automated Health Checks:**
  * **Sample Ratio Mismatch (SRM):** Daily Chi-Square goodness-of-fit test (`p < 0.01` halts readout).
  * **Guardrail Thresholds:** Any statistically significant (`p < 0.05`) increase in `Order 1 Cancel Rate` (> +1.0 pp) or `Avg Delivery ETA` (> +2.0 mins) triggers automatic rollback.
* **Decision Rule:** Experiments must clear **both** conversion significance (`p < 0.05`) **and** positive net contribution margin payback within the 120-day LTV window.

---

## 3. Data Quality & Join Integrity Contracts

1. **Zero Orphan Foreign Keys:** `orders.user_id`, `orders.kitchen_id`, `orders.route_id`, and `orders.weather_hour` must pass `PRAGMA foreign_key_check` with `0` violations before BI refresh.
2. **Weather Alignment:** `orders.order_timestamp` must floor to exact top-of-hour (`YYYY-MM-DD HH:00:00`) before joining against `hourly_weather`.
3. **Grain Separation (Fan-Out Prevention):** `orders` (order grain) and `daily_kitchen_ops` (kitchen-day grain) must never be joined directly; all P&L queries and Power BI models aggregate each fact table independently via `kitchens`.