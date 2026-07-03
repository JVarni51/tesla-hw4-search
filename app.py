#!/usr/bin/env python3
"""
Tesla HW4 Used Search - Streamlit Web App
Run from phone or anywhere via browser (after free deployment).

Local run:
    pip install -r requirements.txt
    streamlit run scripts/tesla_hw4_streamlit.py

Then deploy for free on Streamlit Community Cloud or Render so it's always live from your phone.
"""

import json
import pandas as pd
import requests
import streamlit as st
from datetime import datetime

# ============== CONFIG (same as CLI) ==============
RENO_TARGET = {"name": "Reno NV (14810 Ranch Dr area)", "zip": "89521", "state": "NV"}
WATSONVILLE_TARGET = {"name": "Watsonville CA (524 Browns Valley Road)", "zip": "95076", "state": "CA"}

TAX_RATES = {
    "NV": 0.078,
    "CA": 0.092,
    "DEFAULT": 0.07
}

def estimate_shipping(miles: float) -> float:
    if miles <= 0:
        return 250.0
    if miles < 400:
        rate = 1.65
        base = 150
    elif miles < 1000:
        rate = 1.05
        base = 200
    elif miles < 2000:
        rate = 0.75
        base = 250
    else:
        rate = 0.55
        base = 300
    return round(base + miles * rate, 0)

VALUE_WEIGHTS = {
    "price": 0.35,
    "miles": 0.30,
    "fsd": 0.15,
    "features": 0.10,
    "proximity": 0.10
}

MAX_API_COUNT = 50

def build_tesla_query(model: str, zip_code: str = "89501", count: int = 50, offset: int = 0):
    return {
        "query": {
            "model": model,
            "condition": "used",
            "market": "US",
            "super_region": "north america",
            "language": "en",
            "arrangeby": "plh",
            "order": "asc",
            "zip": zip_code,
            "range": 3000,
            "outsideSearch": True
        },
        "offset": offset,
        "count": min(count, MAX_API_COUNT),
        "outsideOffset": 0,
        "outsideSearch": False
    }

def fetch_tesla_inventory(model: str, zip_code: str = "89501", max_pages: int = 2):
    base_url = "https://www.tesla.com/inventory/api/v1/inventory-results"
    all_results = []
    for page in range(max_pages):
        offset = page * MAX_API_COUNT
        q = build_tesla_query(model, zip_code, count=MAX_API_COUNT, offset=offset)
        params = {
            "query": json.dumps(q["query"]),
            "offset": q["offset"],
            "count": q["count"],
            "outsideOffset": q.get("outsideOffset", 0),
            "outsideSearch": str(q.get("outsideSearch", False)).lower()
        }
        try:
            resp = requests.get(base_url, params=params, timeout=20, headers={
                "User-Agent": "Mozilla/5.0 (compatible; TeslaHW4Search/1.0)",
                "Accept": "application/json"
            })
            resp.raise_for_status()
            data = resp.json()
            results = data.get("results", [])
            if not results:
                break
            all_results.extend(results)
            if len(results) < MAX_API_COUNT:
                break
        except Exception as e:
            st.warning(f"API fetch issue for {model} page {page}: {e}. Partial results may be available.")
            break
    return all_results

def parse_vehicle(v):
    try:
        vin = v.get("VIN", "")
        price = v.get("price", 0) or 0
        odometer = v.get("odometer", 0) or 0
        year = v.get("year", 0) or 0
        model_code = v.get("model", "").lower()
        model_name = "Model Y" if model_code == "my" else "Model 3" if model_code == "m3" else model_code.upper()
        
        trim = v.get("trim", "") or ""
        if not trim:
            title = v.get("title", "") or ""
            if "Performance" in title or "Plaid" in title:
                trim = "Performance"
            elif "Long Range" in title or "LR" in title:
                trim = "Long Range"
            else:
                trim = "Standard / RWD or AWD"
        
        loc = v.get("location", {}) or v.get("pickupLocation", {}) or {}
        city = loc.get("city", "") or v.get("city", "Unknown")
        state = loc.get("state", "") or v.get("state", "US")
        location_str = f"{city}, {state}" if city and state else "US (see Tesla site)"
        
        options = v.get("options", []) or []
        option_codes = [str(o.get("code", o) if isinstance(o, dict) else o).upper() for o in options]
        has_fsd = any("FULL_SELF_DRIVING" in oc or "FSD" in oc or "AUTOPILOT_FULL" in oc for oc in option_codes)
        
        exterior = v.get("exterior", "") or v.get("paint", "")
        interior = v.get("interior", "")
        wheels = v.get("wheels", "")
        
        listing_url = f"https://www.tesla.com/inventory/used/{model_code}?VIN={vin}" if vin else "https://www.tesla.com/inventory/used"
        
        return {
            "VIN": vin,
            "Year": year,
            "Model": model_name,
            "Trim": trim,
            "Price": price,
            "Miles": odometer,
            "Has_FSD": "Yes" if has_fsd else "No",
            "Location": location_str,
            "Exterior": exterior,
            "Interior": interior,
            "Wheels": wheels,
            "Listing_URL": listing_url,
        }
    except Exception:
        return None

def calculate_costs_and_score(row, target: str = "reno"):
    price = row["Price"]
    miles = row["Miles"]
    has_fsd = 1 if row["Has_FSD"] == "Yes" else 0
    
    loc = str(row.get("Location", "")).upper()
    is_west = any(x in loc for x in ["CA", "NV", "OR", "WA", "AZ", "UT", "ID"])
    
    if is_west:
        est_miles = 400 if target == "reno" else 150
    else:
        est_miles = 2200 if target == "reno" else 2400
    
    ship = estimate_shipping(est_miles)
    tax_rate = TAX_RATES.get(target.upper()[:2], TAX_RATES["DEFAULT"])
    tax = round(price * tax_rate, 0)
    total = price + ship + tax
    
    price_score = max(0, (60000 - price) / 35000)
    miles_score = max(0, (40000 - miles) / 35000)
    fsd_score = 1.0 if has_fsd else 0.3
    features_score = 0.7
    proximity_score = 1.0 if is_west else 0.4
    
    value = (VALUE_WEIGHTS["price"] * price_score +
             VALUE_WEIGHTS["miles"] * miles_score +
             VALUE_WEIGHTS["fsd"] * fsd_score +
             VALUE_WEIGHTS["features"] * features_score +
             VALUE_WEIGHTS["proximity"] * proximity_score)
    
    return {
        f"Ship_to_{target.title()}": int(ship),
        f"Tax_{target.title()}": int(tax),
        f"Total_{target.title()}": int(total),
        f"Value_Score_{target.title()}": round(value, 3)
    }

# ============== STREAMLIT UI ==============
st.set_page_config(page_title="Tesla HW4 Used Deals", page_icon="🚗", layout="wide")

st.title("🚗 Tesla HW4 Used Model 3 & Y — Live Search")
st.caption("Search Tesla's official used inventory • Optimized for Watsonville CA & Reno NV • Runs from your phone or anywhere")

with st.sidebar:
    st.header("🔍 Search Filters")
    
    models = st.multiselect("Models", ["Model 3", "Model Y"], default=["Model 3", "Model Y"])
    model_map = {"Model 3": "m3", "Model Y": "my"}
    model_codes = [model_map[m] for m in models]
    
    year_min = st.slider("Minimum Year", 2023, 2026, 2024)
    max_miles = st.slider("Maximum Miles", 0, 60000, 30000, step=1000)
    max_price = st.slider("Maximum Price ($)", 25000, 70000, 55000, step=1000)
    
    include_fsd = st.checkbox("FSD Only (Full Self-Driving)", value=True)
    
    target = st.selectbox("Primary Target Location", 
                          ["Watsonville CA", "Reno NV", "Both (compare)"], 
                          index=0)
    
    sort_option = st.selectbox("Sort by", 
                               ["Best Value", "Lowest Price", "Lowest Miles", 
                                "Lowest Total to Watsonville", "Lowest Total to Reno"])
    
    num_results = st.slider("Max Results to Show", 5, 50, 20)
    
    st.divider()
    st.caption("Estimates only. Verify HW4 via VIN on hw4checker.com. Get real shipping quotes.")

# Main search button
if st.button("🔍 Search Live Tesla Inventory Now", type="primary", use_container_width=True):
    with st.spinner("Fetching latest inventory from Tesla... (this takes 10-20 seconds)"):
        all_vehicles = []
        
        for m in model_codes:
            raw_list = fetch_tesla_inventory(m, "89501", max_pages=2)
            for v in raw_list:
                parsed = parse_vehicle(v)
                if parsed:
                    if parsed["Year"] >= year_min and parsed["Miles"] <= max_miles and parsed["Price"] <= max_price:
                        if include_fsd and parsed["Has_FSD"] != "Yes":
                            continue
                        all_vehicles.append(parsed)
    
    if not all_vehicles:
        st.error("No matching vehicles found. Try relaxing the filters (lower year_min, higher max_miles or max_price).")
        st.stop()
    
    df = pd.DataFrame(all_vehicles)
    
    # Add cost/score columns
    if target == "Reno NV":
        reno_costs = df.apply(lambda r: calculate_costs_and_score(r, "reno"), axis=1, result_type="expand")
        df = pd.concat([df, reno_costs], axis=1)
        sort_col = "Value_Score_Reno"
    elif target == "Watsonville CA":
        watson_costs = df.apply(lambda r: calculate_costs_and_score(r, "watsonville"), axis=1, result_type="expand")
        df = pd.concat([df, watson_costs], axis=1)
        sort_col = "Value_Score_Watsonville"
    else:
        reno_costs = df.apply(lambda r: calculate_costs_and_score(r, "reno"), axis=1, result_type="expand")
        watson_costs = df.apply(lambda r: calculate_costs_and_score(r, "watsonville"), axis=1, result_type="expand")
        df = pd.concat([df, reno_costs, watson_costs], axis=1)
        sort_col = "Value_Score_Watsonville"
    
    # Sorting
    if sort_option == "Lowest Price":
        df = df.sort_values("Price", ascending=True)
    elif sort_option == "Lowest Miles":
        df = df.sort_values("Miles", ascending=True)
    elif sort_option == "Lowest Total to Watsonville":
        df = df.sort_values("Total_Watsonville", ascending=True)
    elif sort_option == "Lowest Total to Reno":
        df = df.sort_values("Total_Reno", ascending=True)
    else:
        df = df.sort_values(sort_col, ascending=False)
    
    df = df.head(num_results).reset_index(drop=True)
    
    st.success(f"Found {len(df)} matching HW4-capable vehicles • Updated: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    
    # Nice display table
    display_cols = ["Year", "Model", "Trim", "Price", "Miles", "Has_FSD", "Location"]
    if "Total_Watsonville" in df.columns:
        display_cols += ["Ship_to_Watsonville", "Total_Watsonville", "Value_Score_Watsonville"]
    if "Total_Reno" in df.columns:
        display_cols += ["Ship_to_Reno", "Total_Reno", "Value_Score_Reno"]
    
    display_df = df[[c for c in display_cols if c in df.columns]].copy()
    
    # Format money columns
    for col in ["Price", "Ship_to_Watsonville", "Total_Watsonville", "Ship_to_Reno", "Total_Reno"]:
        if col in display_df.columns:
            display_df[col] = display_df[col].apply(lambda x: f"${int(x):,}")
    
    st.dataframe(display_df, use_container_width=True, hide_index=True)
    
    # VIN list for verification
    with st.expander("📋 VINs for HW4 Verification (click to copy)"):
        for _, row in df.iterrows():
            st.code(f"{row['VIN']} | {row['Year']} {row['Model']} {row['Trim']} | ${int(row['Price']):,} | {int(row['Miles']):,} mi | FSD: {row['Has_FSD']}")
    
    # Download
    csv = df.to_csv(index=False).encode('utf-8')
    st.download_button(
        label="📥 Download Full Results as CSV",
        data=csv,
        file_name=f"tesla_hw4_deals_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
        mime="text/csv",
        use_container_width=True
    )
    
    st.caption("⚠️ These are estimates only. Always verify HW4 via VIN or in-car menu, get real shipping quotes, and confirm taxes/registration. Inventory changes quickly.")

st.divider()

with st.expander("📱 How to make this always available from your phone (free, 5 minutes)"):
    st.markdown("""
    **Option 1: Streamlit Community Cloud (easiest, recommended)**
    1. Create a free GitHub account if you don't have one
    2. Create a new public repo and upload these files:
       - `tesla_hw4_streamlit.py`
       - `requirements.txt` (add `streamlit` to it)
    3. Go to [share.streamlit.io](https://share.streamlit.io)
    4. Connect your GitHub and deploy the repo
    5. You'll get a permanent URL like `https://yourname-tesla-hw4.streamlit.app`
    6. Open that URL on your phone browser anytime — it stays live 24/7

    **Option 2: Render.com (also free)**
    - Similar process, very reliable.

    Once deployed, bookmark the URL on your phone home screen for app-like access.
    """)

st.caption("Made for easy phone access • Core logic same as the original CLI skill • Tell me what to improve (email alerts, auto daily search, more filters, etc.)")