import math
import os
import sqlite3
import numpy as np
import pandas as pd
from scipy import stats

DB_PATH = os.path.join("data", "processed", "mealpulse.db")
RESULTS_DIR = os.path.join("data", "processed", "ab_and_simulation")
BI_DIR = os.path.join("data", "processed", "powerbi_exports")

pd.set_option("display.max_columns", None)
pd.set_option("display.width", 160)


def two_proportion_ztest(x_ctrl, n_ctrl, x_var, n_var):
    """Compares two conversion rates (Control vs. Variant) and returns lift, z-stat, p-value, and 95% CI."""
    p_ctrl = x_ctrl / n_ctrl
    p_var = x_var / n_var
    diff = p_var - p_ctrl

    # Pooled standard error for hypothesis test (H0: p_var == p_ctrl)
    p_pool = (x_ctrl + x_var) / (n_ctrl + n_var)
    se_pool = math.sqrt(p_pool * (1 - p_pool) * (1 / n_ctrl + 1 / n_var))
    z_stat = diff / se_pool if se_pool > 0 else 0.0
    p_val = 2 * (1 - stats.norm.cdf(abs(z_stat)))

    # Unpooled standard error for 95% confidence interval of the difference
    se_unpooled = math.sqrt((p_ctrl * (1 - p_ctrl) / n_ctrl) + (p_var * (1 - p_var) / n_var))
    ci_low = diff - 1.96 * se_unpooled
    ci_high = diff + 1.96 * se_unpooled

    return {
        "ctrl_rate": p_ctrl,
        "var_rate": p_var,
        "abs_lift": diff,
        "rel_lift_pct": (diff / p_ctrl * 100.0) if p_ctrl > 0 else 0.0,
        "z_stat": z_stat,
        "p_value": p_val,
        "ci_low": ci_low,
        "ci_high": ci_high,
    }


def welch_ttest_summary(ctrl_series, var_series):
    """Compares continuous metrics (e.g., User LTV in INR) without assuming equal variance."""
    c_mean = float(ctrl_series.mean())
    v_mean = float(var_series.mean())
    diff = v_mean - c_mean

    t_stat, p_val = stats.ttest_ind(var_series, ctrl_series, equal_var=False)
    se = math.sqrt(
        (ctrl_series.var(ddof=1) / len(ctrl_series)) +
        (var_series.var(ddof=1) / len(var_series))
    )
    ci_low = diff - 1.96 * se
    ci_high = diff + 1.96 * se

    return {
        "ctrl_mean": c_mean,
        "var_mean": v_mean,
        "abs_lift": diff,
        "rel_lift_pct": (diff / abs(c_mean) * 100.0) if c_mean != 0 else 0.0,
        "t_stat": float(t_stat),
        "p_value": float(p_val),
        "ci_low": ci_low,
        "ci_high": ci_high,
    }


def run_ab_test(conn):
    print("=" * 95)
    print("PART 1: RANDOMIZED A/B TEST READOUT (Control: 20% Off vs. Variant: Free Sample Meal)")
    print("=" * 95)

    # Pull user-level outcomes from SQLite
    query = """
    WITH first_orders AS (
        SELECT
            user_id,
            delivery_eta_mins AS first_eta_mins,
            is_canceled AS first_order_canceled,
            contribution_margin_inr AS first_order_cm,
            ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY order_timestamp ASC) AS rn
        FROM orders
    ),
    user_orders AS (
        SELECT
            user_id,
            COUNT(*) AS total_orders,
            SUM(CASE WHEN is_canceled = 0 THEN 1 ELSE 0 END) AS delivered_orders,
            MAX(CASE WHEN order_type = 'Subscription' THEN 1 ELSE 0 END) AS converted_to_sub,
            CASE WHEN COUNT(*) > 1 THEN 1 ELSE 0 END AS is_repeat_user,
            ROUND(SUM(contribution_margin_inr), 2) AS net_ltv_cm_inr,
            ROUND(SUM(discount_inr), 2) AS total_discount_inr,
            ROUND(SUM(gross_order_value), 2) AS total_gross_rev_inr
        FROM orders
        GROUP BY user_id
    )
    SELECT
        u.user_id,
        u.ab_test_group,
        u.home_kitchen_id,
        u.acquisition_channel,
        COALESCE(uo.total_orders, 0) AS total_orders,
        COALESCE(uo.delivered_orders, 0) AS delivered_orders,
        COALESCE(uo.converted_to_sub, 0) AS converted_to_sub,
        COALESCE(uo.is_repeat_user, 0) AS is_repeat_user,
        COALESCE(uo.net_ltv_cm_inr, 0.0) AS net_ltv_cm_inr,
        COALESCE(uo.total_discount_inr, 0.0) AS total_discount_inr,
        COALESCE(uo.total_gross_rev_inr, 0.0) AS total_gross_rev_inr,
        COALESCE(fo.first_order_cm, 0.0) AS first_order_cm,
        COALESCE(fo.first_eta_mins, 0.0) AS first_eta_mins,
        COALESCE(fo.first_order_canceled, 0) AS first_order_canceled
    FROM users u
    LEFT JOIN user_orders uo ON u.user_id = uo.user_id
    LEFT JOIN first_orders fo ON u.user_id = fo.user_id AND fo.rn = 1;
    """
    df = pd.read_sql_query(query, conn)

    ctrl = df[df["ab_test_group"] == "Control_20Pct_Off"]
    var = df[df["ab_test_group"] == "Variant_Free_Sample"]
    n_ctrl, n_var = len(ctrl), len(var)

    # 1. Sample Ratio Mismatch (SRM) Check
    chi2_stat, srm_p = stats.chisquare([n_ctrl, n_var], f_exp=[(n_ctrl + n_var) / 2] * 2)
    srm_status = "PASS (Valid 50/50 split)" if srm_p >= 0.01 else "FAIL (Investigate randomization!)"
    print(f"\n[Sanity Check] Sample Ratio Mismatch (SRM):")
    print(f"  Control Users: {n_ctrl:,} | Variant Users: {n_var:,} | Chi2={chi2_stat:.3f}, p={srm_p:.4f} -> {srm_status}")

    # 2. Statistical Tests on Primary & Guardrail Metrics
    sub_res = two_proportion_ztest(
        int(ctrl["converted_to_sub"].sum()), n_ctrl,
        int(var["converted_to_sub"].sum()), n_var
    )
    rep_res = two_proportion_ztest(
        int(ctrl["is_repeat_user"].sum()), n_ctrl,
        int(var["is_repeat_user"].sum()), n_var
    )
    cancel_res = two_proportion_ztest(
        int(ctrl["first_order_canceled"].sum()), n_ctrl,
        int(var["first_order_canceled"].sum()), n_var
    )
    ltv_res = welch_ttest_summary(ctrl["net_ltv_cm_inr"], var["net_ltv_cm_inr"])
    ord1_cm_res = welch_ttest_summary(ctrl["first_order_cm"], var["first_order_cm"])
    eta_res = welch_ttest_summary(ctrl["first_eta_mins"], var["first_eta_mins"])

    summary_rows = [
        {
            "metric_category": "Primary",
            "metric": "Subscription Conversion (%)",
            "control_value": round(sub_res["ctrl_rate"] * 100, 2),
            "variant_value": round(sub_res["var_rate"] * 100, 2),
            "abs_diff": round(sub_res["abs_lift"] * 100, 2),
            "rel_lift_pct": round(sub_res["rel_lift_pct"], 2),
            "p_value": round(sub_res["p_value"], 6),
            "ci_95": f"[{sub_res['ci_low']*100:+.2f}pp, {sub_res['ci_high']*100:+.2f}pp]",
            "stat_sig": "YES (p<0.05)" if sub_res["p_value"] < 0.05 else "NO",
        },
        {
            "metric_category": "Primary",
            "metric": "4-Month Net LTV CM / User (INR)",
            "control_value": round(ltv_res["ctrl_mean"], 2),
            "variant_value": round(ltv_res["var_mean"], 2),
            "abs_diff": round(ltv_res["abs_lift"], 2),
            "rel_lift_pct": round(ltv_res["rel_lift_pct"], 2),
            "p_value": round(ltv_res["p_value"], 6),
            "ci_95": f"[Rs {ltv_res['ci_low']:+.2f}, Rs {ltv_res['ci_high']:+.2f}]",
            "stat_sig": "YES (p<0.05)" if ltv_res["p_value"] < 0.05 else "NO",
        },
        {
            "metric_category": "Secondary",
            "metric": "Repeat User Rate (%)",
            "control_value": round(rep_res["ctrl_rate"] * 100, 2),
            "variant_value": round(rep_res["var_rate"] * 100, 2),
            "abs_diff": round(rep_res["abs_lift"] * 100, 2),
            "rel_lift_pct": round(rep_res["rel_lift_pct"], 2),
            "p_value": round(rep_res["p_value"], 6),
            "ci_95": f"[{rep_res['ci_low']*100:+.2f}pp, {rep_res['ci_high']*100:+.2f}pp]",
            "stat_sig": "YES (p<0.05)" if rep_res["p_value"] < 0.05 else "NO",
        },
        {
            "metric_category": "Trade-Off",
            "metric": "Order 1 Contribution Margin (INR)",
            "control_value": round(ord1_cm_res["ctrl_mean"], 2),
            "variant_value": round(ord1_cm_res["var_mean"], 2),
            "abs_diff": round(ord1_cm_res["abs_lift"], 2),
            "rel_lift_pct": round(ord1_cm_res["rel_lift_pct"], 2),
            "p_value": round(ord1_cm_res["p_value"], 6),
            "ci_95": f"[Rs {ord1_cm_res['ci_low']:+.2f}, Rs {ord1_cm_res['ci_high']:+.2f}]",
            "stat_sig": "YES (p<0.05)" if ord1_cm_res["p_value"] < 0.05 else "NO",
        },
        {
            "metric_category": "Guardrail",
            "metric": "Order 1 Cancel Rate (%)",
            "control_value": round(cancel_res["ctrl_rate"] * 100, 2),
            "variant_value": round(cancel_res["var_rate"] * 100, 2),
            "abs_diff": round(cancel_res["abs_lift"] * 100, 2),
            "rel_lift_pct": round(cancel_res["rel_lift_pct"], 2),
            "p_value": round(cancel_res["p_value"], 6),
            "ci_95": f"[{cancel_res['ci_low']*100:+.2f}pp, {cancel_res['ci_high']*100:+.2f}pp]",
            "stat_sig": "YES (p<0.05)" if cancel_res["p_value"] < 0.05 else "NO",
        },
        {
            "metric_category": "Guardrail",
            "metric": "Order 1 Avg Delivery ETA (mins)",
            "control_value": round(eta_res["ctrl_mean"], 2),
            "variant_value": round(eta_res["var_mean"], 2),
            "abs_diff": round(eta_res["abs_lift"], 2),
            "rel_lift_pct": round(eta_res["rel_lift_pct"], 2),
            "p_value": round(eta_res["p_value"], 6),
            "ci_95": f"[{eta_res['ci_low']:+.2f}m, {eta_res['ci_high']:+.2f}m]",
            "stat_sig": "YES (p<0.05)" if eta_res["p_value"] < 0.05 else "NO",
        },
    ]

    ab_summary_df = pd.DataFrame(summary_rows)
    print("\n" + ab_summary_df.to_string(index=False))

    # Business Payback & Annualized Rollout Impact
    incremental_ltv_per_user = ltv_res["abs_lift"]
    incremental_4m_if_100pct_variant = incremental_ltv_per_user * n_ctrl
    annualized_lift = incremental_4m_if_100pct_variant * 3.0

    print("\n[Business Verdict]")
    if sub_res["p_value"] < 0.05 and ltv_res["p_value"] < 0.05 and incremental_ltv_per_user > 0:
        print("  -> SHIP VARIANT (Free Sample Meal on Direct App).")
        print(f"  -> Even though Order 1 loses Rs {abs(ord1_cm_res['var_mean']):.2f}/user upfront, "
              f"higher Direct-App subscription conversion yields +Rs {incremental_ltv_per_user:.2f} MORE net CM per user over 4 months.")
        print(f"  -> Rolling out to the remaining {n_ctrl:,} Control users adds +Rs {incremental_4m_if_100pct_variant:,.0f} per 4 months "
              f"(~Rs {annualized_lift:,.0f}/year across 4 kitchens).")
    else:
        print("  -> DO NOT SHIP YET: Variant did not achieve statistically significant positive net LTV lift.")

    return df, ab_summary_df, incremental_4m_if_100pct_variant


def run_consulting_simulator(conn, ab_rollout_4m_lift):
    print("\n" + "=" * 95)
    print("PART 2: EXECUTIVE WHAT-IF SCENARIO & BREAK-EVEN SIMULATOR (4-MONTH P&L)")
    print("=" * 95)

    # Pull baseline P&L components
    orders = pd.read_sql_query("""
        SELECT o.*, zr.road_distance_km, w.rain_category
        FROM orders o
        JOIN zone_routes zr ON o.route_id = zr.route_id
        JOIN hourly_weather w ON o.weather_hour = w.weather_hour;
    """, conn)
    kitchens = pd.read_sql_query("SELECT * FROM kitchens;", conn)
    ops = pd.read_sql_query("SELECT * FROM daily_kitchen_ops;", conn)

    base_cm = float(orders["contribution_margin_inr"].sum())
    base_wastage = float(ops["wastage_cost_inr"].sum())
    fixed_4m = float(kitchens["monthly_fixed_cost_inr"].sum() * 4)
    base_net_profit = base_cm - base_wastage - fixed_4m

    # Lever 1: Full rollout of winning A/B Variant (Free Sample -> Direct App Subscriptions)
    lever1_gain = round(ab_rollout_4m_lift, 0)

    # Lever 2: Distance-Tiered Delivery Fee (+Rs 20 on One-Off orders >5.5 km, assuming 8% demand drop)
    long_oneoff = orders[(orders["road_distance_km"] > 5.5) & (orders["order_type"] == "One-Off") & (orders["is_canceled"] == 0)]
    retained_long = len(long_oneoff) * 0.92
    lost_long_cm = float(long_oneoff["contribution_margin_inr"].mean()) * (len(long_oneoff) * 0.08) if len(long_oneoff) > 0 else 0.0
    lever2_gain = round((retained_long * 20.0) - lost_long_cm, 0)

    # Lever 3: Dynamic Monsoon Surge Fee (+Rs 20 extra on Heavy Rain One-Offs, assuming 10% drop)
    rain_oneoff = orders[(orders["rain_category"] == "Heavy Rain") & (orders["order_type"] == "One-Off") & (orders["is_canceled"] == 0)]
    retained_rain = len(rain_oneoff) * 0.90
    lost_rain_cm = float(rain_oneoff["contribution_margin_inr"].mean()) * (len(rain_oneoff) * 0.10) if len(rain_oneoff) > 0 else 0.0
    lever3_gain = round((retained_rain * 20.0) - lost_rain_cm, 0)

    # Lever 4: Pre-order / Holiday Prep Forecasting (cuts holiday wastage 50% & normal wastage 25%)
    holiday_waste = float(ops[ops["is_holiday"] == 1]["wastage_cost_inr"].sum())
    normal_waste = float(ops[ops["is_holiday"] == 0]["wastage_cost_inr"].sum())
    lever4_gain = round((holiday_waste * 0.50) + (normal_waste * 0.25), 0)

    # Lever 5: Aggregator-to-Direct Migration (Shift 25% of remaining Aggregator One-Offs to Direct App, saving 24% commission)
    agg_oneoff = orders[(orders["order_channel"] == "Aggregator") & (orders["is_canceled"] == 0)]
    lever5_gain = round(float(agg_oneoff["aggregator_commission_inr"].sum()) * 0.25, 0)

    scenarios = [
        ("0. Current Baseline (4 Months)", 0, base_net_profit),
        ("1. + Ship A/B Winner (Free Sample -> Subs)", lever1_gain, base_net_profit + lever1_gain),
        ("2. + Distance Fee (+Rs 20 for >5.5 km)", lever2_gain, base_net_profit + lever1_gain + lever2_gain),
        ("3. + Rain Surge Recovery (+Rs 20 Heavy Rain)", lever3_gain, base_net_profit + lever1_gain + lever2_gain + lever3_gain),
        ("4. + Smart Holiday & Prep Forecasting", lever4_gain, base_net_profit + lever1_gain + lever2_gain + lever3_gain + lever4_gain),
        ("5. + Shift 25% Aggregator Orders to Direct", lever5_gain, base_net_profit + lever1_gain + lever2_gain + lever3_gain + lever4_gain + lever5_gain),
    ]

    sim_df = pd.DataFrame(scenarios, columns=["scenario_step", "incremental_4m_inr", "cumulative_net_profit_4m_inr"])
    sim_df["annualized_net_profit_inr"] = (sim_df["cumulative_net_profit_4m_inr"] * 3).round(0)

    print(f"\nBaseline 4-Month P&L: CM = Rs {base_cm:,.0f} | Wastage = -Rs {base_wastage:,.0f} | Fixed = -Rs {fixed_4m:,.0f} | Net = Rs {base_net_profit:,.0f}\n")
    print(sim_df.to_string(index=False))

    # Sensitivity Table: Rain Surge Fee vs. Demand Drop Elasticity
    print("\n--- SENSITIVITY MATRIX: Heavy Rain Surge Fee vs. Checkout Drop-Off (4-Month Net Impact in INR) ---")
    surge_fees = [10, 15, 20, 25, 30]
    drop_rates = [0.05, 0.10, 0.15, 0.20]
    avg_rain_cm = float(rain_oneoff["contribution_margin_inr"].mean()) if len(rain_oneoff) > 0 else 0.0
    n_rain = len(rain_oneoff)

    sens_rows = []
    for fee in surge_fees:
        row = {"Extra_Rain_Fee_INR": f"+Rs {fee}"}
        for drop in drop_rates:
            net_impact = round((n_rain * (1 - drop) * fee) - (n_rain * drop * avg_rain_cm), 0)
            row[f"Drop_{int(drop*100)}pct"] = net_impact
        sens_rows.append(row)

    sens_df = pd.DataFrame(sens_rows)
    print(sens_df.to_string(index=False))
    return sim_df, sens_df


def main():
    os.makedirs(RESULTS_DIR, exist_ok=True)
    os.makedirs(BI_DIR, exist_ok=True)

    conn = sqlite3.connect(DB_PATH)
    user_ab_df, ab_summary_df, ab_lift_4m = run_ab_test(conn)
    sim_df, sens_df = run_consulting_simulator(conn, ab_lift_4m)
    conn.close()

    # Save analytical outputs & Power BI exports
    ab_summary_df.to_csv(os.path.join(RESULTS_DIR, "ab_test_summary.csv"), index=False)
    user_ab_df.to_csv(os.path.join(RESULTS_DIR, "ab_user_level.csv"), index=False)
    sim_df.to_csv(os.path.join(RESULTS_DIR, "profit_bridge_scenarios.csv"), index=False)
    sens_df.to_csv(os.path.join(RESULTS_DIR, "rain_surge_sensitivity.csv"), index=False)

    # Copy key tables straight to Power BI folder
    ab_summary_df.to_csv(os.path.join(BI_DIR, "ab_test_summary.csv"), index=False)
    sim_df.to_csv(os.path.join(BI_DIR, "profit_bridge_scenarios.csv"), index=False)
    sens_df.to_csv(os.path.join(BI_DIR, "rain_surge_sensitivity.csv"), index=False)

    print("\n" + "=" * 95)
    print(f"Saved A/B & Simulator CSVs to : {RESULTS_DIR}")
    print(f"Updated Power BI exports in   : {BI_DIR}")
    print("Phase 4 complete!")
    print("=" * 95)


if __name__ == "__main__":
    main()