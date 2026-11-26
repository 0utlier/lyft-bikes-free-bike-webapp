import time

import folium
import requests
import streamlit as st
from folium.plugins import LocateControl
from streamlit_folium import st_folium

# ---- Settings ----
# Stations from every system load at once, so pins show up in whichever city you're in.
SYSTEMS = {
    "nyc": {"name": "Citi Bike", "code": "bkn", "app": "citibike://"},
    "chi": {"name": "Divvy", "code": "chi", "app": "divvy://"},
    "sf":  {"name": "Bay Wheels", "code": "bay", "app": "baywheels://open"},
    "dc":  {"name": "Capital Bikeshare", "code": "dca", "app": "capitalbikeshare://"},
}
HOME_CITY = "chi"                    # which app the "Open app" button opens
HOME_CENTER = (41.9721, -87.6628)    # 60640 (Uptown/Edgewater): where the map starts before it finds you
STALE_AFTER = 30 * 60                # ignore stations that haven't reported in 30 min (frozen counts)

st.set_page_config(page_title="FreE-Bike Map", page_icon="🚲", layout="centered")

st.markdown("""
<style>
  header, footer, #MainMenu {display: none !important;}
  .block-container {padding: 0.5rem 0.5rem 0 !important;}
  /* keep the counter + app button on one row on phones */
  [data-testid="stHorizontalBlock"] {flex-wrap: nowrap !important; gap: 0.5rem !important;}
  [data-testid="stColumn"] {min-width: 0 !important;}
  .app-btn {display:flex; align-items:center; justify-content:center; height:2.5rem;
            background:#0A84FF; color:#fff !important; border-radius:8px;
            text-decoration:none; font-size:0.85rem; font-weight:600; white-space:nowrap;}
</style>
""", unsafe_allow_html=True)


def get(code, name):
    url = f"https://gbfs.lyft.com/gbfs/2.3/{code}/en/{name}.json"
    return requests.get(url, timeout=10).json()["data"]


def load_system(code):
    info = get(code, "station_information")["stations"]
    status = {s["station_id"]: s for s in get(code, "station_status")["stations"]}
    vtypes = get(code, "vehicle_types")["vehicle_types"]
    # Only count bicycles: Divvy also docks scooters, which shouldn't count as e-bikes
    classic_types = {v["vehicle_type_id"] for v in vtypes
                     if v.get("form_factor") == "bicycle" and v.get("propulsion_type") == "human"}
    ebike_types = {v["vehicle_type_id"] for v in vtypes
                   if v.get("form_factor") == "bicycle" and v.get("propulsion_type") != "human"}
    now = time.time()

    stations = []
    for s in info:
        stat = status.get(s["station_id"])
        if (not stat or not stat.get("is_renting") or not stat.get("is_installed")
                or now - stat.get("last_reported", 0) > STALE_AFTER):
            continue
        types = stat.get("vehicle_types_available")
        if types:  # count each kind directly instead of total minus e-bikes
            classic = sum(t["count"] for t in types if t["vehicle_type_id"] in classic_types)
            ebikes = sum(t["count"] for t in types if t["vehicle_type_id"] in ebike_types)
        else:
            ebikes = stat.get("num_ebikes_available", 0)
            classic = stat["num_bikes_available"] - ebikes
        stations.append({"name": s["name"], "lat": s["lat"], "lon": s["lon"],
                         "ebikes": ebikes, "classic": classic})
    return stations


@st.cache_data(ttl=3600)
def app_link(code, platform):
    """The system's own app link, published in its feed (rental_apps)."""
    try:
        apps = get(code, "system_information").get("rental_apps", {})
        entry = apps.get(platform) or apps.get("ios") or {}
        return entry.get("discovery_uri") or entry.get("store_uri")
    except Exception:
        return None


@st.cache_data(ttl=30)
def load_stations():
    stations = []
    for system in SYSTEMS.values():
        try:
            stations += load_system(system["code"])
        except Exception:
            pass  # one city's feed being down shouldn't blank the whole map
    return stations


def ebike_icon(count):
    """The usual blue bike pin, plus a red notification badge with the e-bike count."""
    return folium.DivIcon(icon_size=(35, 45), icon_anchor=(17, 42), class_name="", html=f"""
      <div class="awesome-marker-icon-blue awesome-marker" style="position:relative">
        <i class="fa fa-bicycle icon-white"></i>
        <span style="position:absolute; top:-6px; right:-6px; min-width:18px; height:18px;
                     padding:0 4px; box-sizing:border-box; border-radius:9px; background:#E53935;
                     color:#fff; border:1.5px solid #fff; font:bold 11px/15px sans-serif;
                     text-align:center">{count}</span>
      </div>""")


left, right = st.columns([2, 1], vertical_alignment="center")
with left:
    classic = st.number_input("Classic bikes", min_value=0, value=0, step=1,
                              label_visibility="collapsed")
with right:
    home = SYSTEMS[HOME_CITY]
    ua = st.context.headers.get("User-Agent", "")
    app = app_link(home["code"], "android" if "Android" in ua else "ios") or home["app"]
    st.markdown(f'<a class="app-btn" href="{app}">Open app</a>', unsafe_allow_html=True)

matches = [s for s in load_stations() if s["ebikes"] > 0 and s["classic"] == classic]

m = folium.Map(location=HOME_CENTER, zoom_start=14, tiles="OpenStreetMap")
suffix = f" + {classic} classic" if classic else ""
for s in matches:
    folium.Marker(
        location=(s["lat"], s["lon"]),
        popup=folium.Popup(f"{s['name']}<br>({s['ebikes']} e-bikes{suffix})", max_width=300),
        icon=ebike_icon(s["ebikes"]),
    ).add_to(m)
LocateControl(auto_start=True, flyTo=True, keepCurrentZoomLevel=True).add_to(m)

st_folium(m, height=600, use_container_width=True, returned_objects=[])
