import os
import re
import time
import base64
from datetime import datetime
import requests
import pandas as pd
import folium
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from streamlit_folium import st_folium

# ================= 1. 頁面設定與金鑰 =================
st.set_page_config(page_title="TDX Smart Traffic 智慧路況戰情室", page_icon="🚦", layout="wide")

CLIENT_ID = "gaox035-9d95f589-c740-4680"
CLIENT_SECRET = "st.secrets["CLIENT_SECRET"]"

# ================= 2. 客製化深藍科技風 CSS =================
st.markdown("""
<style>
    .stApp {
        background: radial-gradient(circle at 20% 20%, #0f1c2e 0%, #070d17 100%);
        color: #f8fafc !important;
    }
    section[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #0b1626 0%, #070e1a 100%);
        border-right: 1px solid rgba(56, 139, 253, 0.2);
    }
    /* 強制側邊欄與主畫面所有標籤、選項文字變亮白 */
    section[data-testid="stSidebar"] label,
    section[data-testid="stSidebar"] p,
    section[data-testid="stSidebar"] span,
    .stRadio label p,
    .stSelectbox label p,
    .stMultiSelect label p,
    .stTextInput label p {
        color: #f1f5f9 !important;
    }
    /* 修正收合面板 (Expander) 標題列深色透明底與白字 */
    div[data-testid="stExpander"] details summary {
        background-color: rgba(30, 41, 59, 0.85) !important;
        color: #f8fafc !important;
        border-radius: 8px;
    }
    div[data-testid="stExpander"] details summary p {
        color: #f8fafc !important;
        font-weight: 600;
    }
    /* 修正分頁標籤 (Tabs) 文字顏色 */
    div[data-testid="stTabs"] button[role="tab"],
    div[data-testid="stTabs"] button[role="tab"] p,
    div[data-testid="stTabs"] button[role="tab"] span {
        color: #cbd5e1 !important;
        font-weight: 600 !important;
    }
    div[data-testid="stTabs"] button[role="tab"][aria-selected="true"],
    div[data-testid="stTabs"] button[role="tab"][aria-selected="true"] p {
        color: #38bdf8 !important;
    }
    /* 修正左側按鈕為深藍科技風 */
    section[data-testid="stSidebar"] button[kind="secondary"] {
        background-color: #1e293b !important;
        color: #f8fafc !important;
        border: 1px solid rgba(56, 139, 253, 0.4) !important;
    }
    /* 漸層發光 KPI 卡片 */
    .kpi-card {
        border-radius: 14px;
        padding: 16px 18px;
        color: white;
        box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
        border: 1px solid rgba(255, 255, 255, 0.12);
        display: flex;
        align-items: center;
        gap: 14px;
        margin-bottom: 10px;
    }
    .kpi-blue { background: linear-gradient(135deg, rgba(24, 78, 158, 0.78), rgba(13, 35, 74, 0.92)); }
    .kpi-green { background: linear-gradient(135deg, rgba(22, 115, 86, 0.78), rgba(11, 52, 42, 0.92)); }
    .kpi-orange { background: linear-gradient(135deg, rgba(168, 85, 24, 0.78), rgba(74, 34, 12, 0.92)); }
    .kpi-purple { background: linear-gradient(135deg, rgba(96, 56, 158, 0.78), rgba(43, 22, 74, 0.92)); }
    .kpi-icon {
        font-size: 26px;
        background: rgba(255, 255, 255, 0.12);
        width: 50px;
        height: 50px;
        border-radius: 12px;
        display: flex;
        align-items: center;
        justify-content: center;
    }
    .kpi-label { font-size: 13px; color: #b8c7d9; margin-bottom: 2px; }
    .kpi-value { font-size: 26px; font-weight: 800; line-height: 1.1; }
    .kpi-unit { font-size: 13px; font-weight: 500; color: #cbd5e1; }
    /* 系統監控卡 */
    .sys-monitor {
        background: rgba(13, 25, 45, 0.9);
        border: 1px solid rgba(56, 139, 253, 0.3);
        border-radius: 12px;
        padding: 14px;
        margin-top: 16px;
        font-size: 13px;
    }
    .sys-row {
        display: flex;
        justify-content: space-between;
        padding: 5px 0;
        border-bottom: 1px solid rgba(255, 255, 255, 0.08);
    }
    .sys-row:last-child { border-bottom: none; }
</style>
""", unsafe_allow_html=True)

# ================= 3. API 抓取與效能計時 =================
@st.cache_data(ttl=3600)
def get_token_and_static_data(cid, csecret):
    token_url = "https://tdx.transportdata.tw/auth/realms/TDXConnect/protocol/openid-connect/token"
    res = requests.post(token_url, data={
        "grant_type": "client_credentials",
        "client_id": cid,
        "client_secret": csecret
    })
    res.raise_for_status()
    token = res.json().get("access_token")
    headers = {"Authorization": f"Bearer {token}"}

    sec_url = "https://tdx.transportdata.tw/api/basic/v2/Road/Traffic/Section/Freeway?$format=JSON"
    sections = requests.get(sec_url, headers=headers).json().get("Sections", [])
    info_dict = {}
    for s in sections:
        sid = s.get("SectionID")
        raw_name = s.get("SectionName", f"路段 {sid}")
        clean_span = re.sub(r"^.*?\((.*?)\)$", r"\1", raw_name)
        parts = clean_span.split("到") if "到" in clean_span else [clean_span, ""]
        start_pt = parts[0].strip()
        end_pt = parts[1].strip() if len(parts) > 1 else ""

        info_dict[sid] = {
            "name": raw_name,
            "clean_span": clean_span,
            "start_pt": start_pt,
            "end_pt": end_pt,
            "road": s.get("RoadName", "其他國道"),
            "direction": s.get("RoadDirection", ""),
            "speed_limit": s.get("SpeedLimit", 100),
            "length": s.get("SectionLength", 0)
        }

    shape_url = "https://tdx.transportdata.tw/api/basic/v2/Road/Traffic/SectionShape/Freeway?$format=JSON"
    shapes = requests.get(shape_url, headers=headers).json().get("SectionShapes", [])
    shape_dict = {}
    for item in shapes:
        sid = item.get("SectionID")
        wkt = item.get("Geometry", "")
        pairs = re.findall(r"(\d+\.\d+)\s+(\d+\.\d+)", wkt)
        if pairs:
            shape_dict[sid] = [[float(lat), float(lon)] for lon, lat in pairs]

    return token, info_dict, shape_dict

@st.cache_data(ttl=60)
def get_live_traffic_and_alerts(token, info_dict):
    t0 = time.perf_counter()
    headers = {"Authorization": f"Bearer {token}"}

    live_url = "https://tdx.transportdata.tw/api/basic/v2/Road/Traffic/Live/Freeway?$format=JSON"
    live_list = requests.get(live_url, headers=headers).json().get("LiveTraffics", [])

    alert_url = "https://tdx.transportdata.tw/api/basic/v2/Road/Traffic/Live/Alert/Freeway?$format=JSON"
    alert_res = requests.get(alert_url, headers=headers)
    alerts = alert_res.json().get("LiveAlerts", []) if alert_res.status_code == 200 else []

    latency_ms = int((time.perf_counter() - t0) * 1000)

    status_map = {
        "1": ("🟢 順暢", "#2ecc71"),
        "2": ("🟡 車多", "#f1c40f"),
        "3": ("🟠 略為壅塞", "#e67e22"),
        "4": ("🔴 壅塞", "#e74c3c"),
        "5": ("🟣 嚴重壅塞", "#9b59b6")
    }
    dir_map = {"S": "南下", "N": "北上", "E": "東向", "W": "西向"}

    rows = []
    for item in live_list:
        sid = item.get("SectionID")
        speed = item.get("TravelSpeed", 0)
        t_time = item.get("TravelTime", 0)
        level = str(item.get("CongestionLevel", "0"))
        status_text, color = status_map.get(level, ("⚪ 未知", "#95a5a6"))

        info = info_dict.get(sid)
        if info and speed > 0:
            free_flow_sec = (info["length"] / info["speed_limit"]) * 3600 if info["speed_limit"] > 0 else t_time
            delay_min = max(0, round((t_time - free_flow_sec) / 60, 1))
            est_travel_min = round(t_time / 60, 1)
            dir_label = dir_map.get(info["direction"], "雙向")

            rows.append({
                "SectionID": sid,
                "國道別": info["road"],
                "方向": dir_label,
                "路段名稱": info["name"],
                "區間簡稱": info["clean_span"],
                "起點": info["start_pt"],
                "終點": info["end_pt"],
                "即時車速(km/h)": speed,
                "速限(km/h)": info["speed_limit"],
                "路段長度(km)": info["length"],
                "預估行駛(分)": est_travel_min,
                "預估延誤(分)": delay_min,
                "壅塞等級": level,
                "路況狀態": status_text,
                "線條顏色": color
            })
    return pd.DataFrame(rows), alerts, latency_ms, datetime.now().strftime("%H:%M:%S")

# ================= 4. 左側品牌側邊欄 =================
with st.sidebar:
    st.markdown("""
    <div style="text-align:center; padding: 8px 0 12px 0;">
        <svg width="64" height="64" viewBox="0 0 100 100" xmlns="http://www.w3.org/2000/svg">
            <polygon points="44,12 56,12 84,88 16,88" fill="#1e293b" stroke="#38bdf8" stroke-width="3"/>
            <polygon points="48,15 52,15 76,85 68,85" fill="#10b981"/>
            <polygon points="48,15 52,15 32,85 24,85" fill="#3b82f6"/>
            <line x1="50" y1="20" x2="50" y2="85" stroke="#fbbf24" stroke-width="2.5" stroke-dasharray="6,5"/>
        </svg>
        <div style="font-size:20px; font-weight:800; color:#ffffff;">TDX Smart Traffic</div>
        <div style="font-size:12px; color:#64b5f6;">國道即時路況分析系統</div>
    </div>
    """, unsafe_allow_html=True)

if CLIENT_ID == "你的_TDX_CLIENT_ID" or not CLIENT_ID.strip():
    st.warning("⚠️ 請先填入你的 TDX Client ID 與 Client Secret！")
    st.stop()

try:
    with st.spinner("正在連線 TDX 交通資料庫並量測即時回應..."):
        token, info_dict, shape_dict = get_token_and_static_data(CLIENT_ID.strip(), CLIENT_SECRET.strip())
        df, alerts, api_latency, update_time = get_live_traffic_and_alerts(token, info_dict)
except Exception as e:
    st.error(f"❌ TDX API 連線失敗：{e}")
    st.stop()

with st.sidebar:
    with st.expander("🛣️ 路線與行車方向篩選", expanded=True):
        road_options = ["全部國道"] + sorted(df["國道別"].unique().tolist())
        selected_road = st.selectbox("選擇國道", road_options)
        dir_options = ["全部方向", "南下", "北上", "東向", "西向"]
        selected_dir = st.radio("行車方向", dir_options, horizontal=True)

    with st.expander("🚦 路況壅塞等級篩選", expanded=False):
        status_options = df["路況狀態"].unique().tolist()
        selected_status = st.multiselect("顯示路況狀態", status_options, default=status_options)

    if st.button("🔄 立即重新抓取最新路況", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

    # 自動讀取同資料夾內的 sidebar_bg 夜景圖作為監控卡背景
    base_dir = os.path.dirname(os.path.abspath(__file__))
    bg_style = "background: rgba(13, 25, 45, 0.9);"
    for fname in ["sidebar_bg.png", "sidebar_bg.png.png", "sidebar_bg.jpg", "sidebar_bg.jpeg"]:
        img_path = os.path.join(base_dir, fname)
        if os.path.exists(img_path):
            with open(img_path, "rb") as img_file:
                b64_img = base64.b64encode(img_file.read()).decode()
            mime = "jpeg" if fname.endswith(("jpg", "jpeg")) else "png"
            bg_style = (
                f"background-image: linear-gradient(180deg, rgba(11, 22, 38, 0.35) 0%, rgba(7, 14, 26, 0.88) 70%), "
                f"url('data:image/{mime};base64,{b64_img}'); "
                f"background-size: cover; background-position: center top;"
            )
            break

    st.markdown(f"""
    <div class="sys-monitor" style="{bg_style} min-height: 270px; display: flex; flex-direction: column; justify-content: flex-end;">
        <div style="font-weight:700; color:#38bdf8; margin-bottom:8px; font-size:14px; text-shadow: 0 1px 4px #000;">🖥️ TDX API 系統監控卡</div>
        <div class="sys-row">
            <span style="color:#e2e8f0;">系統狀態</span>
            <span style="color:#10b981; font-weight:700;">● 連線正常</span>
        </div>
        <div class="sys-row">
            <span style="color:#e2e8f0;">API 實測回應</span>
            <span style="color:#ffffff; font-weight:600;">{api_latency} ms</span>
        </div>
        <div class="sys-row">
            <span style="color:#e2e8f0;">最後更新時間</span>
            <span style="color:#ffffff; font-weight:600;">{update_time}</span>
        </div>
        <div class="sys-row">
            <span style="color:#e2e8f0;">有效監測筆數</span>
            <span style="color:#ffffff; font-weight:600;">{len(df)} 段</span>
        </div>
        <div class="sys-row">
            <span style="color:#e2e8f0;">即時事件通報</span>
            <span style="color:#fbbf24; font-weight:600;">{len(alerts)} 件</span>
        </div>
        <div class="sys-row">
            <span style="color:#e2e8f0;">資料來源</span>
            <span style="color:#f8fafc;">交通部 TDX 平台</span>
        </div>
    </div>
    """, unsafe_allow_html=True)

# 套用篩選
filtered_df = df.copy()
if selected_road != "全部國道":
    filtered_df = filtered_df[filtered_df["國道別"] == selected_road]
if selected_dir != "全部方向":
    filtered_df = filtered_df[filtered_df["方向"] == selected_dir]
if selected_status:
    filtered_df = filtered_df[filtered_df["路況狀態"].isin(selected_status)]

# ================= 5. 頂部標題列 + 搜尋與匯出 =================
head_c1, head_c2 = st.columns([3.2, 1.3])
with head_c1:
    st.markdown(f"""
    <div style="display:flex; align-items:baseline; gap:14px; margin-bottom:4px;">
        <h2 style="margin:0; color:#ffffff;">🚦 國道即時路況戰情室</h2>
        <span style="background:rgba(56,189,248,0.15); border:1px solid rgba(56,189,248,0.35); color:#7dd3fc; padding:3px 10px; border-radius:20px; font-size:13px;">
            🕒 最後更新：{update_time}
        </span>
    </div>
    """, unsafe_allow_html=True)

top_c1, top_c2 = st.columns([4, 1])
with top_c1:
    keyword = st.text_input("🔍 搜尋交流道 / 起訖點（例如：高雄、鼎金、楠梓、林口、圓山）", "")
with top_c2:
    st.markdown("<div style='margin-top: 28px;'></div>", unsafe_allow_html=True)
    export_df = filtered_df.drop(columns=["線條顏色"], errors="ignore")
    st.download_button(
        label="⬇️ 匯出 CSV 報表",
        data=export_df.to_csv(index=False).encode("utf-8-sig"),
        file_name="tdx_freeway_traffic.csv",
        mime="text/csv",
        use_container_width=True
    )

if keyword.strip():
    filtered_df = filtered_df[filtered_df["路段名稱"].str.contains(keyword.strip(), case=False, na=False)]

# ================= 6. 四張發光漸層 KPI 卡片 =================
avg_speed = round(filtered_df["即時車速(km/h)"].mean(), 1) if not filtered_df.empty else 0
congested_cnt = len(filtered_df[filtered_df["壅塞等級"].isin(["3", "4", "5"])])
max_delay = filtered_df["預估延誤(分)"].max() if not filtered_df.empty else 0

k1, k2, k3, k4 = st.columns(4)
with k1:
    st.markdown(f"""
    <div class="kpi-card kpi-blue">
        <div class="kpi-icon">🚘</div>
        <div>
            <div class="kpi-label">國道即時監測路段</div>
            <div class="kpi-value">{len(filtered_df)} <span class="kpi-unit">段</span></div>
        </div>
    </div>""", unsafe_allow_html=True)
with k2:
    st.markdown(f"""
    <div class="kpi-card kpi-green">
        <div class="kpi-icon">⏱️</div>
        <div>
            <div class="kpi-label">平均即時車速</div>
            <div class="kpi-value">{avg_speed} <span class="kpi-unit">km/h</span></div>
        </div>
    </div>""", unsafe_allow_html=True)
with k3:
    st.markdown(f"""
    <div class="kpi-card kpi-orange">
        <div class="kpi-icon">⚠️</div>
        <div>
            <div class="kpi-label">壅塞警示路段</div>
            <div class="kpi-value">{congested_cnt} <span class="kpi-unit">段</span></div>
        </div>
    </div>""", unsafe_allow_html=True)
with k4:
    st.markdown(f"""
    <div class="kpi-card kpi-purple">
        <div class="kpi-icon">🕒</div>
        <div>
            <div class="kpi-label">最大單段延誤</div>
            <div class="kpi-value">{max_delay} <span class="kpi-unit">分鐘</span></div>
        </div>
    </div>""", unsafe_allow_html=True)

# ================= 7. 中段：明亮國道路網地圖 + 去重複起訖點排行榜 =================
map_col, rank_col = st.columns([1.85, 1.15])

with map_col:
    m_head1, m_head2 = st.columns([1.4, 1])
    with m_head1:
        st.subheader("🗺️ 國道即時路網圖")
    with m_head2:
        map_style = st.radio("底圖模式", ["明亮街道圖", "衛星地形圖"], horizontal=True, label_visibility="collapsed")

    all_coords = []
    for sid in filtered_df["SectionID"]:
        if sid in shape_dict:
            all_coords.extend(shape_dict[sid])

    if all_coords:
        center_lat = sum(c[0] for c in all_coords) / len(all_coords)
        center_lon = sum(c[1] for c in all_coords) / len(all_coords)
        zoom_start = 11 if (keyword.strip() or selected_road != "全部國道") else 8
    else:
        center_lat, center_lon, zoom_start = 23.7, 120.95, 8

    if map_style == "明亮街道圖":
        m = folium.Map(location=[center_lat, center_lon], zoom_start=zoom_start, tiles="OpenStreetMap")
    else:
        m = folium.Map(
            location=[center_lat, center_lon],
            zoom_start=zoom_start,
            tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
            attr="Esri Satellite"
        )
        folium.TileLayer(
            tiles="https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}",
            attr="Esri Labels",
            overlay=True
        ).add_to(m)

    for _, row in filtered_df.iterrows():
        sid = row["SectionID"]
        coords = shape_dict.get(sid)
        if coords:
            popup_html = (
                f"<b>{row['國道別']} ({row['方向']})</b><br>"
                f"起訖：{row['起點']} ➔ {row['終點']}<br>"
                f"狀態：{row['路況狀態']}<br>"
                f"車速：{row['即時車速(km/h)']} km/h (速限 {row['速限(km/h)']})<br>"
                f"行駛：{row['預估行駛(分)']} 分鐘 (延誤 +{row['預估延誤(分)']} 分)"
            )
            folium.PolyLine(
                locations=coords,
                color=row["線條顏色"],
                weight=5.5 if row["壅塞等級"] in ["3", "4", "5"] else 4,
                opacity=0.92,
                tooltip=f"{row['國道別']} {row['方向']} ({row['起點']}➔{row['終點']}) {row['即時車速(km/h)']} km/h",
                popup=folium.Popup(popup_html, max_width=280)
            ).add_to(m)

    st_folium(m, width=None, height=460, returned_objects=[])

with rank_col:
    st.subheader("🏆 即時塞車排行榜")
    top_slow = filtered_df.sort_values(by=["即時車速(km/h)", "預估延誤(分)"], ascending=[True, False]).head(5)
    if top_slow.empty:
        st.info("目前篩選條件下無對應路段資料。")
    else:
        medal_colors = ["#ef4444", "#f97316", "#eab308", "#3b82f6", "#64748b"]
        for idx, (_, row) in enumerate(top_slow.iterrows()):
            badge_bg = medal_colors[idx]
            speed_pct = min(100, int((row["即時車速(km/h)"] / max(1, row["速限(km/h)"])) * 100))
            route_span = f"{row['起點']} ➔ {row['終點']}" if row["終點"] else row["區間簡稱"]
            st.markdown(f"""
            <div style="background:rgba(17,30,52,0.88); border:1px solid rgba(56,139,253,0.22); border-radius:10px; padding:10px 14px; margin-bottom:9px;">
                <div style="display:flex; justify-content:space-between; align-items:center;">
                    <div style="display:flex; align-items:center; gap:10px;">
                        <span style="background:{badge_bg}; color:white; font-weight:bold; width:24px; height:24px; border-radius:50%; display:inline-flex; align-items:center; justify-content:center; font-size:12px;">{idx+1}</span>
                        <div>
                            <div style="font-size:12px; color:#60a5fa; font-weight:700;">{row['國道別']} · {row['方向']}</div>
                            <div style="font-weight:700; color:#f8fafc; font-size:14px;">{route_span}</div>
                            <div style="font-size:12px; color:#94a3b8;">車速 <b>{row['即時車速(km/h)']} km/h</b> ｜ 延誤 <span style="color:#f87171;">+{row['預估延誤(分)']} 分</span></div>
                        </div>
                    </div>
                </div>
                <div style="background:#1e293b; height:6px; border-radius:4px; margin-top:7px; overflow:hidden;">
                    <div style="background:{row['線條顏色']}; width:{speed_pct}%; height:100%;"></div>
                </div>
            </div>
            """, unsafe_allow_html=True)

# ================= 8. 下段：雙分頁車速分析圖 + 真實路段情報與事故通報 =================
bot_c1, bot_c2 = st.columns([1.55, 1.45])

with bot_c1:
    st.subheader("📊 車速瓶頸與速限落差分析")
    tab_bar, tab_line = st.tabs(["📉 低速瓶頸長條圖", "📈 即時車速 vs 速限折線圖"])
    chart_df = filtered_df.sort_values(by="即時車速(km/h)", ascending=True).head(10)

    with tab_bar:
        if not chart_df.empty:
            fig_bar = px.bar(
                chart_df,
                x="即時車速(km/h)",
                y="區間簡稱",
                orientation="h",
                color="路況狀態",
                color_discrete_map={
                    "🟢 順暢": "#2ecc71",
                    "🟡 車多": "#f1c40f",
                    "🟠 略為壅塞": "#e67e22",
                    "🔴 壅塞": "#e74c3c",
                    "🟣 嚴重壅塞": "#9b59b6",
                    "⚪ 未知": "#95a5a6"
                },
                template="plotly_dark",
                height=260
            )
            fig_bar.update_traces(
                texttemplate="%{x} km/h",
                textposition="outside",
                textfont=dict(color="#f8fafc", size=12)
            )
            fig_bar.update_layout(
                paper_bgcolor="rgba(15,27,46,0.6)",
                plot_bgcolor="rgba(15,27,46,0.2)",
                font=dict(color="#f8fafc", size=13),
                xaxis=dict(
                    title=dict(text="即時車速 (km/h)", font=dict(color="#f8fafc")),
                    tickfont=dict(color="#cbd5e1"),
                    gridcolor="rgba(255,255,255,0.1)",
                    range=[0, max(chart_df["即時車速(km/h)"].max() * 1.25, 50)]
                ),
                yaxis=dict(
                    title=dict(text="", font=dict(color="#f8fafc")),
                    tickfont=dict(color="#f8fafc", size=13),
                    categoryorder="total descending"
                ),
                margin=dict(l=10, r=20, t=10, b=10),
                showlegend=False
            )
            st.plotly_chart(fig_bar, use_container_width=True)

    with tab_line:
        if not chart_df.empty:
            fig_line = go.Figure()
            fig_line.add_trace(go.Scatter(
                x=chart_df["區間簡稱"],
                y=chart_df["即時車速(km/h)"],
                mode="lines+markers",
                name="即時車速",
                line=dict(color="#38bdf8", width=3),
                marker=dict(size=8)
            ))
            fig_line.add_trace(go.Scatter(
                x=chart_df["區間簡稱"],
                y=chart_df["速限(km/h)"],
                mode="lines+markers",
                name="法定速限",
                line=dict(color="#f87171", width=2, dash="dash")
            ))
            fig_line.update_layout(
                template="plotly_dark",
                paper_bgcolor="rgba(15,27,46,0.6)",
                plot_bgcolor="rgba(15,27,46,0.2)",
                font=dict(color="#f8fafc", size=13),
                xaxis=dict(
                    tickfont=dict(color="#f8fafc", size=11),
                    gridcolor="rgba(255,255,255,0.08)"
                ),
                yaxis=dict(
                    title=dict(text="車速 (km/h)", font=dict(color="#f8fafc")),
                    tickfont=dict(color="#cbd5e1"),
                    gridcolor="rgba(255,255,255,0.1)"
                ),
                height=260,
                margin=dict(l=10, r=10, t=25, b=10),
                legend=dict(
                    font=dict(color="#f8fafc"),
                    orientation="h",
                    yanchor="bottom",
                    y=1.02,
                    xanchor="right",
                    x=1
                )
            )
            st.plotly_chart(fig_line, use_container_width=True)

with bot_c2:
    st.subheader("📋 瓶頸路段詳細情報 & TDX 即時事件")
    if not filtered_df.empty:
        focus_row = filtered_df.sort_values(by="即時車速(km/h)", ascending=True).iloc[0]
        is_smooth = focus_row["壅塞等級"] in ["1", "2"]
        badge_color = "#10b981" if is_smooth else "#ef4444"
        status_msg = "路況順暢 · 可正常通行" if is_smooth else "車流壅塞 · 建議提前改道"
        span_title = f"{focus_row['起點']} ➔ {focus_row['終點']}" if focus_row["終點"] else focus_row["區間簡稱"]

        alert_html = "<div style='color:#94a3b8; font-size:12px;'>目前 TDX 國道事件庫無重大封閉通報。</div>"
        if alerts:
            first_alert = alerts[0]
            a_title = first_alert.get("Title", "國道即時路況通報")
            a_desc = first_alert.get("Description", "")[:65] + "..."
            alert_html = f"<div style='color:#fbbf24; font-size:12px;'>⚠️ <b>{a_title}</b>：{a_desc}</div>"

        st.markdown(f"""
        <div style="background:rgba(15,27,46,0.85); border:1px solid rgba(56,139,253,0.25); border-radius:14px; padding:16px; height:295px; display:flex; flex-direction:column; justify-content:space-between;">
            <div>
                <div style="display:flex; justify-content:space-between; align-items:center;">
                    <span style="font-size:16px; font-weight:800; color:#38bdf8;">{focus_row['國道別']} · {focus_row['方向']}</span>
                    <span style="background:rgba(255,255,255,0.08); padding:2px 8px; border-radius:6px; font-size:12px; color:#cbd5e1;">ID: {focus_row['SectionID']}</span>
                </div>
                <div style="font-size:18px; font-weight:800; color:#ffffff; margin:4px 0 10px 0;">{span_title}</div>
                <div style="display:grid; grid-template-columns:1fr 1fr; gap:8px; background:rgba(0,0,0,0.25); padding:10px; border-radius:8px; font-size:13px;">
                    <div>即時車速：<b>{focus_row['即時車速(km/h)']} km/h</b></div>
                    <div>法定速限：<b>{focus_row['速限(km/h)']} km/h</b></div>
                    <div>路段長度：<b>{focus_row['路段長度(km)']} km</b></div>
                    <div>預估延誤：<b style="color:#f87171;">+{focus_row['預估延誤(分)']} 分鐘</b></div>
                </div>
            </div>
            <div style="background:rgba(251,191,36,0.08); border:1px solid rgba(251,191,36,0.25); padding:8px 10px; border-radius:8px;">
                {alert_html}
            </div>
            <div style="padding:8px 12px; border-radius:8px; background:rgba(0,0,0,0.3); border-left:4px solid {badge_color}; font-size:13px; font-weight:700; color:{badge_color};">
                {status_msg}（預估行駛時間 {focus_row['預估行駛(分)']} 分鐘）
            </div>
        </div>
        """, unsafe_allow_html=True)