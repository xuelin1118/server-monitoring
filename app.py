from datetime import datetime, timedelta
from html import escape
import hmac
from io import BytesIO
import os
import random
import statistics
import time

import mysql.connector
import numpy as np
import pandas as pd
import requests
import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

# 1. 頁面基本設定（全域只能呼叫一次）
st.set_page_config(
    page_title="伺服器資源使用監控系統", page_icon="💻", layout="wide"
)

CPU_WARNING_THRESHOLD = 70.0
CPU_ALERT_THRESHOLD = 80.0
RAM_WARNING_THRESHOLD = 75.0
RAM_ALERT_THRESHOLD = 85.0
NETWORK_WARNING_THRESHOLD = 350.0
NETWORK_ALERT_THRESHOLD = 425.0
RACK_ASSIGNMENTS = {
    f"server_{server_number:02d}": 43 - server_number
    for server_number in range(1, 6)
}


def metric_status(value, warning_threshold, alert_threshold):
  if value >= alert_threshold:
    return "status-high"
  if value >= warning_threshold:
    return "status-warning"
  return "status-normal"


def queue_internet_speed_test():
  st.session_state["internet_speed_test_requested"] = True
  st.session_state["internet_speed_test_running"] = True


def config_boolean(value, default=False):
  if isinstance(value, bool):
    return value
  if value is None:
    return default
  normalized = str(value).strip().lower()
  if normalized in {"1", "true", "yes", "on"}:
    return True
  if normalized in {"0", "false", "no", "off"}:
    return False
  return default


# 2. 載入 CSS 樣式
st.markdown(
    """
    <style>
    .stApp {
        background: #eef3f8;
        color: #1d3552;
    }
    [data-testid="stHeader"] {
        background: rgba(255, 255, 255, 0.92);
        border-bottom: 1px solid #dce6ef;
    }
    [data-testid="stTabs"] [role="tab"],
    [data-testid="stTabs"] [role="tab"] * {
        color: #1d3552 !important;
        opacity: 1;
    }
    [data-testid="stSidebarCollapseButton"],
    [data-testid="stSidebarCollapseButton"] button,
    [data-testid="stExpandSidebarButton"],
    [data-testid="stExpandSidebarButton"] button,
    [data-testid="stSidebarCollapsedControl"],
    [data-testid="stSidebarCollapsedControl"] button,
    [data-testid="collapsedControl"],
    [data-testid="collapsedControl"] button {
        min-width: 44px;
        min-height: 44px;
        border: 2px solid #55e5f4;
        border-radius: 12px;
        background: #ffffff !important;
        box-shadow: 0 0 20px rgba(85, 229, 244, 0.65);
        color: #536b7d !important;
    }
    [data-testid="stSidebarCollapseButton"] svg,
    [data-testid="stSidebarCollapseButton"] button svg,
    [data-testid="stExpandSidebarButton"] svg,
    [data-testid="stExpandSidebarButton"] button svg,
    [data-testid="stSidebarCollapsedControl"] svg,
    [data-testid="stSidebarCollapsedControl"] button svg,
    [data-testid="collapsedControl"] svg,
    [data-testid="collapsedControl"] button svg {
        width: 1.35rem;
        height: 1.35rem;
        color: #536b7d !important;
    }
    [data-testid="stSidebarCollapseButton"]:hover,
    [data-testid="stSidebarCollapseButton"] button:hover,
    [data-testid="stExpandSidebarButton"]:hover,
    [data-testid="stExpandSidebarButton"] button:hover,
    [data-testid="stSidebarCollapsedControl"]:hover,
    [data-testid="stSidebarCollapsedControl"] button:hover,
    [data-testid="collapsedControl"]:hover,
    [data-testid="collapsedControl"] button:hover {
        border-color: #55e5f4;
        background: #ffffff !important;
        box-shadow: 0 0 24px rgba(85, 229, 244, 0.9);
        color: #536b7d !important;
    }
    [data-testid="stSidebarCollapseButton"]:focus-visible,
    [data-testid="stSidebarCollapseButton"] button:focus-visible,
    [data-testid="stExpandSidebarButton"]:focus-visible,
    [data-testid="stExpandSidebarButton"] button:focus-visible,
    [data-testid="stSidebarCollapsedControl"]:focus-visible,
    [data-testid="stSidebarCollapsedControl"] button:focus-visible {
        outline: 3px solid #ffffff;
        outline-offset: 3px;
    }
    .main .block-container {
        max-width: 1600px;
        padding-top: 2rem;
        padding-bottom: 3rem;
    }
    .dashboard-hero {
        position: relative;
        overflow: hidden;
        margin: 0.5rem 0 2rem;
        padding: 1.8rem 2rem;
        border: 1px solid rgba(75, 211, 255, 0.24);
        border-radius: 20px;
        background: linear-gradient(115deg, rgba(13, 35, 57, 0.96), rgba(15, 28, 54, 0.88));
        box-shadow: 0 18px 55px rgba(0, 0, 0, 0.24), inset 0 1px rgba(255, 255, 255, 0.06);
    }
    .dashboard-kicker {
        margin-bottom: 0.65rem;
        color: #55e5f4;
        font-size: 0.76rem;
        font-weight: 700;
        letter-spacing: 0.16em;
    }
    .dashboard-hero h1 {
        margin: 0;
        color: #f2f8ff;
        font-size: clamp(1.8rem, 3vw, 2.65rem);
        font-weight: 750;
        letter-spacing: 0.025em;
    }
    .dashboard-hero p {
        margin: 0.6rem 0 0;
        color: #a9bed3;
        font-size: 1rem;
    }
    h2, h3 {
        color: #183b5b !important;
        letter-spacing: 0.015em;
    }
    .server-card {
        min-height: 160px;
        padding: 1.15rem 1.25rem;
        border: 1px solid rgba(95, 188, 226, 0.2);
        border-radius: 16px;
        background: linear-gradient(145deg, rgba(15, 35, 55, 0.94), rgba(12, 25, 42, 0.94));
        box-shadow: 0 10px 28px rgba(0, 0, 0, 0.18), inset 0 1px rgba(255, 255, 255, 0.035);
    }

    .rack-shell {
        max-width: 900px;
        margin: 0 auto;
        padding: 1rem;
        border: 1px solid rgba(75, 211, 255, 0.28);
        border-radius: 18px;
        background: linear-gradient(145deg, rgba(10, 23, 39, 0.96), rgba(13, 30, 48, 0.94));
        box-shadow: 0 16px 42px rgba(0, 0, 0, 0.24);
    }

    .rack-heading {
        margin: 0 0 0.8rem;
        color: #55e5f4;
        font-size: 0.85rem;
        font-weight: 700;
        letter-spacing: 0.12em;
    }

    .rack-unit {
        display: grid;
        grid-template-columns: 58px minmax(110px, 1fr) 2fr;
        align-items: center;
        gap: 0.8rem;
        min-height: 58px;
        margin: 0.4rem 0;
        padding: 0.65rem 0.9rem;
        border: 1px solid rgba(95, 188, 226, 0.2);
        border-left: 4px solid #35d3e6;
        border-radius: 10px;
        background: rgba(17, 39, 59, 0.88);
    }

    .rack-unit-alert {
        border-color: rgba(255, 72, 107, 0.7);
        border-left-color: #ff647c;
        background: rgba(71, 23, 42, 0.72);
    }

    .rack-unit-warning {
        border-color: rgba(245, 185, 66, 0.65);
        border-left-color: #f5b942;
        background: rgba(75, 58, 25, 0.65);
    }

    .rack-position {
        color: #8fa9bf;
        font-size: 0.78rem;
        font-weight: 700;
    }

    .rack-server {
        color: #e8f7ff;
        font-weight: 700;
    }

    .rack-reading {
        color: #a9bed3;
        font-size: 0.84rem;
        text-align: right;
    }

    .server-card-title {
        margin-bottom: 0.55rem;
        color: #111827 !important;
        font-size: 0.92rem;
        font-weight: 650;
    }

    .server-reading {
        display: flex;
        justify-content: space-between;
        gap: 0.4rem;
        padding: 0.25rem 0;
        color: #111827;
        font-size: 0.84rem;
    }

    .server-reading strong {
        font-size: 0.98rem;
        font-variant-numeric: tabular-nums;
    }

    .status-normal {
        color: #55e5a4;
    }

    .status-warning {
        color: #f5b942;
        text-shadow: 0 0 12px rgba(245, 185, 66, 0.3);
    }

    .status-high {
        color: #ff647c;
        text-shadow: 0 0 12px rgba(255, 72, 107, 0.35);
    }

    .status-info {
        color: #55e5f4;
    }
    .login-shell {
        max-width: 520px;
        margin: 8vh auto 0;
        padding: 2.25rem 2.25rem 2rem;
        border: 1px solid rgba(85, 229, 244, 0.28);
        border-radius: 22px;
        background: linear-gradient(145deg, rgba(15, 42, 64, 0.98), rgba(10, 24, 43, 0.98));
        box-shadow: 0 24px 70px rgba(0, 0, 0, 0.38);
        text-align: center;
    }
    .login-logo {
        margin-bottom: 0.8rem;
        font-size: 3.5rem;
    }
    .login-shell h1 {
        margin: 0;
        color: #f2f8ff;
        font-size: 1.75rem;
    }
    .login-shell p {
        margin: 0.55rem 0 1.5rem;
        color: #a9bed3;
    }
    [data-testid="stForm"] label,
    [data-testid="stForm"] label p {
        color: #294860 !important;
        -webkit-text-fill-color: #294860;
    }
    [data-testid="stForm"] input {
        color: #183b5b !important;
        -webkit-text-fill-color: #183b5b;
    }
    [data-testid="stForm"] input {
        background: #ffffff !important;
        border-color: #b8cad8 !important;
        caret-color: #183b5b;
    }
    [data-testid="stForm"] input::placeholder {
        color: #7d91a3 !important;
        -webkit-text-fill-color: #7d91a3;
    }
    [data-testid="stSidebar"] {
        border-right: 1px solid #dce6ef;
        background: #ffffff;
        box-shadow: 6px 0 24px rgba(31, 78, 121, 0.06);
    }
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] {
        color: #294860;
    }
    [data-testid="stSidebar"] .stButton button,
    [data-testid="stSidebar"] .stDownloadButton button,
    [data-testid="stSidebar"] .stLinkButton a {
        min-height: 44px;
        border: 1px solid #d5e2ed;
        border-radius: 10px;
        background: #f8fbfd;
        color: #1d4f73 !important;
        font-weight: 650;
        transition: 0.2s ease;
    }
    [data-testid="stSidebar"] .stButton button:hover,
    [data-testid="stSidebar"] .stDownloadButton button:hover,
    [data-testid="stSidebar"] .stLinkButton a:hover {
        border-color: #55e5f4;
        box-shadow: 0 8px 22px rgba(85, 229, 244, 0.12);
        transform: translateY(-1px);
    }
    .dashboard-hero {
        border: 1px solid #dce6ef;
        background: #ffffff;
        box-shadow: 0 10px 30px rgba(31, 78, 121, 0.08);
    }
    .dashboard-kicker {
        color: #3276a8;
    }
    .dashboard-hero h1 {
        color: #183b5b;
    }
    .dashboard-hero p {
        color: #60758a;
    }
    [data-testid="stTabs"] [role="tab"] {
        min-height: 48px;
        margin-right: 0.25rem;
        border: 1px solid #dce6ef;
        border-radius: 10px;
        background: #ffffff;
        padding: 0.5rem 0.9rem;
    }
    [data-testid="stTabs"] [role="tab"][aria-selected="true"] {
        border-color: #77add1;
        background: #eaf4fb;
        box-shadow: inset 0 -3px #3276a8;
    }
    .server-card {
        min-height: 168px;
        border: 1px solid #dce6ef;
        background: #ffffff;
        box-shadow: 0 8px 24px rgba(31, 78, 121, 0.08);
        transition: 0.2s ease;
    }
    .server-card:hover {
        border-color: rgba(85, 229, 244, 0.42);
        transform: translateY(-2px);
    }
    [data-testid="stDataFrame"],
    [data-testid="stTable"] {
        border: 1px solid #dce6ef;
        border-radius: 14px;
        overflow: hidden;
        background: #ffffff;
        box-shadow: 0 8px 24px rgba(31, 78, 121, 0.08);
    }
    [data-testid="stMetric"] {
        min-height: 112px;
        border: 1px solid #dce6ef;
        border-radius: 16px;
        padding: 1rem 1.15rem;
        background: #ffffff;
        box-shadow: 0 8px 24px rgba(31, 78, 121, 0.08);
    }
    [data-testid="stMetricLabel"],
    [data-testid="stMetricDelta"] {
        color: #60758a !important;
    }
    [data-testid="stMetricValue"] {
        color: #183b5b !important;
    }
    .login-shell {
        max-width: 520px;
        margin: 7vh auto 1.25rem;
        padding: 2.25rem 2.25rem 1.8rem;
        border: 1px solid #dce6ef;
        border-radius: 18px;
        background: #ffffff;
        box-shadow: 0 18px 50px rgba(31, 78, 121, 0.12);
    }
    .login-shell h1 {
        color: #183b5b;
    }
    .login-shell p {
        color: #60758a;
    }
    [data-testid="stForm"] {
        padding: 1.15rem;
        border: 1px solid #dce6ef;
        border-radius: 12px;
        background: #f8fbfd;
        box-shadow: none;
    }
    [data-testid="stForm"] button {
        min-height: 48px;
        border: 1px solid #55e5f4;
        border-radius: 12px;
        background: linear-gradient(135deg, #1a8eaa, #246da8) !important;
        box-shadow: 0 10px 24px rgba(85, 229, 244, 0.14);
        font-size: 1rem;
        font-weight: 750;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

try:
  auth_config = st.secrets.get("auth", {})
except StreamlitSecretNotFoundError:
  auth_config = {}

login_username = os.getenv("APP_USERNAME") or auth_config.get("username", "admin")
login_password = os.getenv("APP_PASSWORD") or auth_config.get("password", "admin")

if "authenticated" not in st.session_state:
  st.session_state["authenticated"] = False

if not st.session_state["authenticated"]:
  st.markdown(
      """
      <div class="login-shell">
          <div class="login-logo">🖥️</div>
          <h1>伺服器資源使用監控系統</h1>
          <p>請登入以進入管理與監控介面</p>
      </div>
      """,
      unsafe_allow_html=True,
  )
  login_left, login_center, login_right = st.columns([1, 2, 1])
  with login_center:
    with st.form("login_form", clear_on_submit=False):
      username = st.text_input("帳號")
      password = st.text_input("密碼", type="password")
      submitted = st.form_submit_button("登入系統", use_container_width=True)

    if submitted:
      username_ok = hmac.compare_digest(str(username), str(login_username))
      password_ok = hmac.compare_digest(str(password), str(login_password))
      if username_ok and password_ok:
        st.session_state["authenticated"] = True
        st.session_state["login_username"] = str(username)
        st.rerun()
      else:
        st.error("帳號或密碼錯誤")
  st.stop()

st.markdown(
    """
    <div class="dashboard-hero">
        <div class="dashboard-kicker">SERVER ROOM / LIVE MONITORING</div>
        <h1>🖥️ 伺服器資源使用監控系統</h1>
        <p>從 MySQL 即時追蹤伺服器效能與運作狀態。</p>
    </div>
    """,
    unsafe_allow_html=True,
)


# 4. 資料庫操作
def get_db_connection():
  try:
    secret_config = st.secrets.get("mysql", {})
  except StreamlitSecretNotFoundError:
    secret_config = {}

  config = {
      "host": os.getenv("MYSQL_HOST") or secret_config.get("host"),
      "port": int(
          os.getenv("MYSQL_PORT") or secret_config.get("port", 3306)
      ),
      "user": os.getenv("MYSQL_USER") or secret_config.get("user"),
      "password": os.getenv("MYSQL_PASSWORD") or secret_config.get("password"),
      "database": os.getenv("MYSQL_DATABASE") or secret_config.get("database"),
      "connection_timeout": int(
          os.getenv("MYSQL_CONNECTION_TIMEOUT")
          or secret_config.get("connection_timeout", 10)
      ),
  }
  ssl_required = (
      os.getenv("MYSQL_SSL_REQUIRED", "").lower() in {"1", "true", "yes"}
      or bool(secret_config.get("ssl_required", False))
  )
  ssl_ca = os.getenv("MYSQL_SSL_CA") or secret_config.get("ssl_ca")
  if ssl_required:
    config.update(
        {
            "ssl_disabled": False,
            "use_pure": True,
        }
    )
    if ssl_ca:
      config.update(
          {
              "ssl_ca": ssl_ca,
              "ssl_verify_cert": True,
          }
      )
  missing_settings = [
      name for name, value in config.items() if value is None or value == ""
  ]
  if missing_settings:
    raise RuntimeError(
        "資料庫設定不完整，請設定 MYSQL_HOST、MYSQL_USER、MYSQL_PASSWORD、"
        "MYSQL_DATABASE，或在 Streamlit Secrets 中設定 [mysql]。"
    )
  return mysql.connector.connect(**config)


def measure_internet_speed():
  base_url = "https://speed.cloudflare.com"
  latency_samples = []

  with requests.Session() as session:
    for _ in range(5):
      started = time.perf_counter()
      with session.get(
          f"{base_url}/__down",
          params={"bytes": 1024},
          timeout=(5, 15),
      ) as response:
        response.raise_for_status()
        _ = response.content
      latency_samples.append((time.perf_counter() - started) * 1000)

    download_bytes = 10_000_000
    started = time.perf_counter()
    downloaded_bytes = 0
    with session.get(
        f"{base_url}/__down",
        params={"bytes": download_bytes},
        stream=True,
        timeout=(5, 60),
    ) as response:
      response.raise_for_status()
      for chunk in response.iter_content(chunk_size=64 * 1024):
        downloaded_bytes += len(chunk)
    if downloaded_bytes == 0:
      raise RuntimeError("測速服務未傳回下載資料。")
    download_mbps = (
        downloaded_bytes * 8 / (time.perf_counter() - started) / 1_000_000
    )

    upload_payload = b"0" * 5_000_000
    started = time.perf_counter()
    with session.post(
        f"{base_url}/__up",
        data=upload_payload,
        headers={"Content-Type": "application/octet-stream"},
        timeout=(5, 60),
    ) as response:
      response.raise_for_status()
    upload_mbps = (
        len(upload_payload) * 8 / (time.perf_counter() - started) / 1_000_000
    )

  return {
      "download_mbps": round(download_mbps, 2),
      "upload_mbps": round(upload_mbps, 2),
      "latency_ms": round(statistics.median(latency_samples), 1),
      "jitter_ms": round(statistics.pstdev(latency_samples), 1),
      "tested_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
  }


def load_data(start_time):
  conn = get_db_connection()
  query = """
      SELECT `timestamp`, server_id, cpu_usage, ram_usage, network_bandwidth
      FROM server_metrics
  """
  params = None
  if start_time is not None:
    query += " WHERE `timestamp` >= %s"
    params = (start_time,)
  query += " ORDER BY `timestamp` DESC"

  try:
    return pd.read_sql(query, conn, params=params)
  finally:
    conn.close()


def write_live_samples():
  conn = get_db_connection()
  cursor = conn.cursor()
  timestamp = datetime.now().replace(microsecond=0)
  records = [
      (
          timestamp,
          server_id,
          round(random.uniform(10.0, 90.0), 2),
          round(random.uniform(30.0, 85.0), 2),
          round(random.uniform(50.0, 500.0), 2),
      )
      for server_id in RACK_ASSIGNMENTS
  ]
  try:
    cursor.executemany(
        """
        INSERT INTO server_metrics
            (`timestamp`, server_id, cpu_usage, ram_usage, network_bandwidth)
        VALUES (%s, %s, %s, %s, %s)
        """,
        records,
    )
    conn.commit()
  finally:
    cursor.close()
    conn.close()


def load_data_page(start_time, page, page_size, server_id=None):
  conn = get_db_connection()
  where_parts = []
  params = []
  if start_time is not None:
    where_parts.append("`timestamp` >= %s")
    params.append(start_time)
  if server_id:
    where_parts.append("server_id = %s")
    params.append(server_id)

  where_clause = f" WHERE {' AND '.join(where_parts)}" if where_parts else ""
  count_query = f"SELECT COUNT(*) AS total FROM server_metrics{where_clause}"
  data_query = (
      "SELECT `timestamp`, server_id, cpu_usage, ram_usage, "
      "network_bandwidth FROM server_metrics"
      f"{where_clause} ORDER BY `timestamp` DESC LIMIT %s OFFSET %s"
  )
  try:
    total = int(pd.read_sql(count_query, conn, params=tuple(params)).iloc[0]["total"])
    page_df = pd.read_sql(
        data_query,
        conn,
        params=tuple(params + [page_size, (page - 1) * page_size]),
    )
    return total, page_df
  finally:
    conn.close()


def build_history_summary(df):
  summary = df.copy()
  summary["timestamp"] = pd.to_datetime(summary["timestamp"], errors="coerce")
  summary["normal"] = (
      (summary["cpu_usage"] < CPU_WARNING_THRESHOLD)
      & (summary["ram_usage"] < RAM_WARNING_THRESHOLD)
      & (summary["network_bandwidth"] < NETWORK_WARNING_THRESHOLD)
  )
  summary["warning"] = (
      ~summary["normal"]
      & ~(
          (summary["cpu_usage"] >= CPU_ALERT_THRESHOLD)
          | (summary["ram_usage"] >= RAM_ALERT_THRESHOLD)
          | (summary["network_bandwidth"] >= NETWORK_ALERT_THRESHOLD)
      )
  )
  summary["alert"] = (
      (summary["cpu_usage"] >= CPU_ALERT_THRESHOLD)
      | (summary["ram_usage"] >= RAM_ALERT_THRESHOLD)
      | (summary["network_bandwidth"] >= NETWORK_ALERT_THRESHOLD)
  )

  records = []
  for server_id, server_df in summary.groupby("server_id", sort=True):
    server_record = {"伺服器": server_id}
    for label, column in (
        ("CPU (%)", "cpu_usage"),
        ("記憶體 (%)", "ram_usage"),
        ("網路 (Mbps)", "network_bandwidth"),
    ):
      server_record[f"{label} 平均"] = round(server_df[column].mean(), 1)
      peak_index = server_df[column].idxmax()
      server_record[f"{label} 峰值"] = round(server_df.loc[peak_index, column], 1)
      server_record[f"{label} 峰值時間"] = server_df.loc[
          peak_index, "timestamp"
      ].strftime("%Y-%m-%d %H:%M:%S")
    server_record["正常比例"] = round(
        server_df["normal"].mean() * 100, 1
    )
    server_record["黃色留意次數"] = int(server_df["warning"].sum())
    server_record["紅色警報次數"] = int(server_df["alert"].sum())
    records.append(server_record)

  return {
      "normal_ratio": round(summary["normal"].mean() * 100, 1),
      "warning_count": int(summary["warning"].sum()),
      "alert_count": int(summary["alert"].sum()),
      "server_summary": pd.DataFrame(records),
  }


def load_alert_event_count(start_time):
  conn = get_db_connection()
  query = "SELECT COUNT(*) AS total FROM alert_events"
  params = None
  if start_time is not None:
    query += " WHERE started_at >= %s"
    params = (start_time,)
  try:
    return int(pd.read_sql(query, conn, params=params).iloc[0]["total"])
  finally:
    conn.close()


def sync_alert_events(latest_df):
  conn = get_db_connection()
  cursor = conn.cursor()
  try:
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS alert_events (
            id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
            server_id VARCHAR(128) NOT NULL,
            metric VARCHAR(32) NOT NULL,
            started_at DATETIME NOT NULL,
            last_seen_at DATETIME NOT NULL,
            resolved_at DATETIME NULL,
            peak_value DECIMAL(10, 2) NOT NULL,
            status ENUM('active', 'resolved') NOT NULL DEFAULT 'active',
            INDEX idx_alert_history_started (started_at),
            INDEX idx_alert_active_lookup (server_id, metric, status)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """
    )
    now = datetime.now().replace(microsecond=0)

    for row in latest_df.itertuples():
      for metric, value, alert_threshold in (
          ("CPU", float(row.cpu_usage), CPU_ALERT_THRESHOLD),
          ("記憶體", float(row.ram_usage), RAM_ALERT_THRESHOLD),
          ("網路", float(row.network_bandwidth), NETWORK_ALERT_THRESHOLD),
      ):
        cursor.execute(
            """
            SELECT id FROM alert_events
            WHERE server_id = %s AND metric = %s AND status = 'active'
            ORDER BY id DESC LIMIT 1
            """,
            (str(row.server_id), metric),
        )
        active_event = cursor.fetchone()

        if value >= alert_threshold:
          if active_event:
            cursor.execute(
                """
                UPDATE alert_events
                SET last_seen_at = %s,
                    peak_value = GREATEST(peak_value, %s)
                WHERE id = %s
                """,
                (now, value, active_event[0]),
            )
          else:
            cursor.execute(
                """
                INSERT INTO alert_events
                    (server_id, metric, started_at, last_seen_at, peak_value, status)
                VALUES (%s, %s, %s, %s, %s, 'active')
                """,
                (str(row.server_id), metric, now, now, value),
            )
        elif active_event:
          cursor.execute(
              """
              UPDATE alert_events
              SET status = 'resolved', last_seen_at = %s, resolved_at = %s
              WHERE id = %s
              """,
              (now, now, active_event[0]),
          )

    conn.commit()
    return pd.read_sql(
        """
        SELECT server_id, metric, status, started_at, last_seen_at,
               resolved_at, peak_value
        FROM alert_events
        ORDER BY CASE WHEN status = 'active' THEN 0 ELSE 1 END,
                 started_at DESC
        LIMIT 200
        """,
        conn,
    )
  finally:
    cursor.close()
    conn.close()


def estimate_next_value(history, metric):
  recent = history.loc[:, ["timestamp", metric]].dropna().copy()
  recent["timestamp"] = pd.to_datetime(recent["timestamp"])
  recent = recent.loc[
      recent["timestamp"] >= datetime.now() - timedelta(hours=1)
  ].sort_values("timestamp")
  minute_averages = (
      recent.set_index("timestamp")[metric].resample("1min").mean().dropna()
  )
  if len(minute_averages) < 3:
    return None

  minutes = (
      minute_averages.index - minute_averages.index[0]
  ).total_seconds() / 60
  slope, intercept = np.polyfit(
      minutes, minute_averages.to_numpy(dtype=float), 1
  )
  estimate = intercept + slope * (minutes[-1] + 15)
  return round(float(np.clip(estimate, 0, 100)), 1)


def build_forecast(df, latest_df):
  records = []
  for row in latest_df.itertuples():
    history = df.loc[df["server_id"] == row.server_id]
    cpu_now = float(row.cpu_usage)
    ram_now = float(row.ram_usage)
    cpu_estimate = estimate_next_value(history, "cpu_usage")
    ram_estimate = estimate_next_value(history, "ram_usage")
    warnings = []

    if cpu_now >= CPU_ALERT_THRESHOLD:
      warnings.append("CPU 目前超標")
    elif cpu_estimate is not None and cpu_estimate >= CPU_ALERT_THRESHOLD:
      warnings.append("CPU 預計超標")
    if ram_now >= RAM_ALERT_THRESHOLD:
      warnings.append("記憶體目前超標")
    elif ram_estimate is not None and ram_estimate >= RAM_ALERT_THRESHOLD:
      warnings.append("記憶體預計超標")

    records.append(
        {
            "伺服器": row.server_id,
            "CPU 目前 (%)": cpu_now,
            "CPU 15 分鐘估算 (%)": cpu_estimate,
            "記憶體目前 (%)": ram_now,
            "記憶體 15 分鐘估算 (%)": ram_estimate,
            "趨勢預警": "、".join(warnings) if warnings else "未預估超標",
        }
    )
  return pd.DataFrame(records)


def build_local_diagnosis(latest_df, forecast_df):
  forecast_by_server = (
        forecast_df.set_index("伺服器") if not forecast_df.empty else None
  )
  records = []

  for row in latest_df.itertuples():
    cpu_value = float(row.cpu_usage)
    ram_value = float(row.ram_usage)
    forecast = (
          forecast_by_server.loc[row.server_id]
          if forecast_by_server is not None
          and row.server_id in forecast_by_server.index
          else None
    )
    cpu_estimate = forecast["CPU 15 分鐘估算 (%)"] if forecast is not None else None
    ram_estimate = (
          forecast["記憶體 15 分鐘估算 (%)"] if forecast is not None else None
    )
    cpu_high = cpu_value >= CPU_ALERT_THRESHOLD
    ram_high = ram_value >= RAM_ALERT_THRESHOLD
    cpu_predicted = (
          not cpu_high
          and pd.notna(cpu_estimate)
          and cpu_estimate >= CPU_ALERT_THRESHOLD
    )
    ram_predicted = (
          not ram_high
          and pd.notna(ram_estimate)
          and ram_estimate >= RAM_ALERT_THRESHOLD
    )
    cpu_warning = cpu_value >= CPU_WARNING_THRESHOLD
    ram_warning = ram_value >= RAM_WARNING_THRESHOLD

    if pd.isna(cpu_value) or pd.isna(ram_value):
      level = "⚪ 資料不足"
      observation = "CPU 或記憶體監控值缺漏，無法完成可靠診斷。"
      recommendation = "確認監控代理程式與資料收集流程正常後，再重新檢視診斷。"
    elif cpu_high and ram_high:
      level = "🔴 嚴重"
      observation = (
          "CPU 與記憶體皆已達紅色警報門檻，伺服器可能正承受整體資源壓力。"
      )
      recommendation = (
          "檢查高耗用程序與近期工作負載，排查記憶體洩漏或異常流量；"
          "必要時分流工作負載或擴充資源。"
      )
    elif cpu_high:
      level = "🔴 嚴重"
      observation = (
          f"CPU 使用率 {cpu_value:.1f}% 已達紅色警報門檻"
          f"（{CPU_ALERT_THRESHOLD:g}%）。"
      )
      if cpu_estimate is not None and pd.notna(cpu_estimate):
        observation += f" 15 分鐘估算為 {cpu_estimate:.1f}%。"
      recommendation = (
          "檢查 CPU 高耗用程序、排程工作及近期流量；"
          "若負載持續，考慮分流或調整服務資源。"
      )
    elif ram_high:
      level = "🔴 嚴重"
      observation = (
          f"記憶體使用率 {ram_value:.1f}% 已達紅色警報門檻"
          f"（{RAM_ALERT_THRESHOLD:g}%）。"
      )
      if ram_estimate is not None and pd.notna(ram_estimate):
        observation += f" 15 分鐘估算為 {ram_estimate:.1f}%。"
      recommendation = (
          "檢查記憶體高耗用程序與快取，排查記憶體洩漏；"
          "必要時重啟異常服務或增加可用記憶體。"
      )
    elif cpu_predicted and ram_predicted:
      level = "🟠 預警"
      observation = (
          f"CPU 與記憶體目前低於門檻，但 15 分鐘估算將分別達 "
          f"{cpu_estimate:.1f}% 與 {ram_estimate:.1f}%。"
      )
      recommendation = (
          "提早檢查排程與預期流量，並準備分流或釋放資源，"
          "避免負載持續上升後超標。"
      )
    elif cpu_predicted or ram_predicted:
      metric = "CPU" if cpu_predicted else "記憶體"
      estimate = cpu_estimate if cpu_predicted else ram_estimate
      level = "🟡 趨勢預警"
      observation = (
          f"{metric} 目前尚未達紅色警報，但依近期趨勢 15 分鐘估算為 "
          f"{estimate:.1f}%，可能達到紅色警報門檻。"
      )
      recommendation = (
          f"觀察 {metric} 高耗用程序及近期負載變化，"
          "並預先評估分流或釋放資源。"
      )
    elif cpu_warning or ram_warning:
      warning_metrics = []
      if cpu_warning:
        warning_metrics.append(f"CPU {cpu_value:.1f}%（留意門檻 {CPU_WARNING_THRESHOLD:g}%）")
      if ram_warning:
        warning_metrics.append(
            f"記憶體 {ram_value:.1f}%（留意門檻 {RAM_WARNING_THRESHOLD:g}%）"
        )
      level = "🟡 留意"
      observation = "、".join(warning_metrics) + "，尚未達紅色警報門檻。"
      recommendation = "持續觀察資源使用率與負載趨勢，必要時檢查高耗用程序。"
    else:
      level = "🟢 正常"
      if pd.notna(cpu_estimate) and pd.notna(ram_estimate):
        observation = (
            "CPU 與記憶體目前皆低於留意門檻，近期趨勢未顯示 15 分鐘內達紅色警報門檻。"
        )
        recommendation = (
            "維持監控；若服務反應變慢，請搭配應用程式與系統日誌檢查。"
        )
      else:
        observation = (
            "CPU 與記憶體目前皆低於留意門檻，但趨勢資料不足，無法完成 15 分鐘預估。"
        )
        recommendation = "持續收集監控資料後再檢視趨勢；若服務異常，請搭配系統日誌檢查。"

    records.append(
        {
            "伺服器": row.server_id,
            "診斷等級": level,
            "觀察結果": observation,
            "建議處置": recommendation,
        }
    )

  return pd.DataFrame(records)


def build_rack_layout(latest_df):
  latest_by_server = (
      latest_df.set_index("server_id") if not latest_df.empty else None
  )
  records = []
  for server_id, rack_unit in sorted(
      RACK_ASSIGNMENTS.items(), key=lambda item: item[1], reverse=True
  ):
    if latest_by_server is not None and server_id in latest_by_server.index:
      values = latest_by_server.loc[server_id]
      cpu_value = float(values["cpu_usage"])
      ram_value = float(values["ram_usage"])
      bandwidth_value = float(values["network_bandwidth"])
      red_alert = (
          cpu_value >= CPU_ALERT_THRESHOLD
          or ram_value >= RAM_ALERT_THRESHOLD
          or bandwidth_value >= NETWORK_ALERT_THRESHOLD
      )
      yellow_warning = (
          cpu_value >= CPU_WARNING_THRESHOLD
          or ram_value >= RAM_WARNING_THRESHOLD
          or bandwidth_value >= NETWORK_WARNING_THRESHOLD
      )
      status = "警戒" if red_alert else "留意" if yellow_warning else "正常"
    else:
      cpu_value = None
      ram_value = None
      bandwidth_value = None
      status = "無資料"
    records.append(
        {
            "機櫃": "Rack A",
            "U 位": f"U{rack_unit}",
            "伺服器": server_id,
            "CPU (%)": cpu_value,
            "記憶體 (%)": ram_value,
            "網路頻寬 (Mbps，模擬)": bandwidth_value,
            "狀態": status,
        }
    )
  return pd.DataFrame(records)


def build_ops_report(
    df,
    latest_df,
    forecast_df,
    alert_history_df,
    rack_df,
    selected_time_range,
    history_error,
):
  output = BytesIO()
  timestamps = pd.to_datetime(df["timestamp"], errors="coerce").dropna()
  data_period = (
      f"{timestamps.min()} ~ {timestamps.max()}" if not timestamps.empty else "無資料"
  )
  current_alerts = sum(
      int(float(row.cpu_usage) >= CPU_ALERT_THRESHOLD)
      + int(float(row.ram_usage) >= RAM_ALERT_THRESHOLD)
      + int(float(row.network_bandwidth) >= NETWORK_ALERT_THRESHOLD)
      for row in latest_df.itertuples()
  )
  summary_df = pd.DataFrame(
      [
          ("報告產生時間", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
          ("資料時間範圍", selected_time_range),
          ("實際資料區間", data_period),
          ("監控資料筆數", len(df)),
          ("伺服器數量", latest_df["server_id"].nunique()),
          ("目前超標項目數", current_alerts),
          (
              "資源分級門檻",
              f"CPU {CPU_WARNING_THRESHOLD:g}% / {CPU_ALERT_THRESHOLD:g}%；"
              f"記憶體 {RAM_WARNING_THRESHOLD:g}% / {RAM_ALERT_THRESHOLD:g}%；"
              f"網路 {NETWORK_WARNING_THRESHOLD:g} / {NETWORK_ALERT_THRESHOLD:g} Mbps",
          ),
          (
              "頻寬數值說明",
              "server_metrics 中的 network_bandwidth 為模擬數值，非實際網路測速。",
          ),
          (
              "警報歷史保存狀態",
              f"失敗：{history_error}" if history_error else "正常",
          ),
          ("預測說明", "近 1 小時每分鐘平均值線性外推 15 分鐘，僅供趨勢參考"),
      ],
      columns=["項目", "內容"],
  )
  metric_summary = (
      df.groupby("server_id")
      .agg(
          CPU平均=("cpu_usage", "mean"),
          CPU最高=("cpu_usage", "max"),
          記憶體平均=("ram_usage", "mean"),
          記憶體最高=("ram_usage", "max"),
          頻寬平均=("network_bandwidth", "mean"),
          頻寬最高=("network_bandwidth", "max"),
      )
      .round(2)
      .reset_index()
      .rename(columns={"server_id": "伺服器"})
  )
  latest_report = latest_df.copy()
  latest_report["機櫃 U 位"] = latest_report["server_id"].map(
      {server: f"U{unit}" for server, unit in RACK_ASSIGNMENTS.items()}
  )

  with pd.ExcelWriter(output, engine="openpyxl") as writer:
    summary_df.to_excel(writer, sheet_name="維運摘要", index=False)
    latest_report.to_excel(writer, sheet_name="最新狀態", index=False)
    metric_summary.to_excel(writer, sheet_name="指標彙總", index=False)
    forecast_df.to_excel(writer, sheet_name="趨勢預估", index=False)
    alert_history_df.to_excel(writer, sheet_name="警報歷史", index=False)
    rack_df.to_excel(writer, sheet_name="機櫃配置", index=False)
  return output.getvalue()


# 5. 依側邊欄選取的時間範圍讀取資料
st.sidebar.title("⚙️ 篩選與下載")
st.sidebar.caption(
    f"登入使用者：{st.session_state.get('login_username', '使用者')}"
)
if st.sidebar.button("登出", use_container_width=True):
  st.session_state["authenticated"] = False
  st.session_state.pop("login_username", None)
  st.rerun()
grafana_url = "https://laptop-mdbbluac.tail6196de.ts.net:8443"
if grafana_url:
  st.sidebar.link_button(
      "📊 開啟 Grafana 儀表板",
      grafana_url,
      use_container_width=True,
  )

time_ranges = {
    "即時（最近 5 分鐘）": timedelta(minutes=5),
    "過去 1 小時": timedelta(hours=1),
    "過去 24 小時": timedelta(hours=24),
    "全部歷史": None,
}
selected_time_range = st.sidebar.selectbox(
    "資料時間範圍", list(time_ranges.keys()), index=0
)
selected_delta = time_ranges[selected_time_range]
range_end = datetime.now().replace(microsecond=0)
start_time = range_end - selected_delta if selected_delta else None

try:
  app_config = st.secrets.get("app", {})
except StreamlitSecretNotFoundError:
  app_config = {}
auto_refresh_enabled = config_boolean(
    os.getenv("AUTO_REFRESH_ENABLED")
    if os.getenv("AUTO_REFRESH_ENABLED") is not None
    else app_config.get("auto_refresh_enabled", True),
    default=True,
)

if st.sidebar.button("立即重新整理", use_container_width=True):
  st.rerun()

st.sidebar.divider()
st.sidebar.subheader("🌐 外網速度測試")
st.sidebar.caption(
    "測試 Streamlit 執行主機；Cloudflare 會取得對外 IP。"
    "每次測試約下載 10 MB、上傳 5 MB。"
)
st.sidebar.button(
    "開始測速",
    key="run_internet_speed_test",
    on_click=queue_internet_speed_test,
)
if st.session_state.pop("internet_speed_test_requested", False):
  st.session_state.pop("internet_speed_test_result", None)
  st.session_state.pop("internet_speed_test_error", None)
  try:
    with st.spinner("正在連線 Cloudflare 測速…"):
      st.session_state["internet_speed_test_result"] = measure_internet_speed()
  except (requests.RequestException, RuntimeError) as e:
    st.session_state["internet_speed_test_error"] = str(e)
  finally:
    st.session_state["internet_speed_test_running"] = False
  st.rerun()

speed_test_error = st.session_state.get("internet_speed_test_error")
if speed_test_error:
  st.sidebar.error(f"測速失敗：{speed_test_error}")
speed_test_result = st.session_state.get("internet_speed_test_result")
if speed_test_result:
  st.sidebar.metric(
      "下載速度", f"{speed_test_result['download_mbps']:.2f} Mbps"
  )
  st.sidebar.metric(
      "上傳速度", f"{speed_test_result['upload_mbps']:.2f} Mbps"
  )
  st.sidebar.caption(
      f"延遲 {speed_test_result['latency_ms']:.1f} ms"
      f"・抖動 {speed_test_result['jitter_ms']:.1f} ms"
  )
  st.sidebar.caption(f"最近測試：{speed_test_result['tested_at']}")

try:
  df = load_data(start_time)
except Exception as e:
  st.error(f"無法連線或讀取資料庫：{e}")
  st.stop()

latest_df = (
    df.drop_duplicates(subset=["server_id"], keep="first")
    .sort_values("server_id")
    if not df.empty
    else df.copy()
)
history_error = None
try:
  alert_history_df = sync_alert_events(latest_df)
except (mysql.connector.Error, pd.errors.DatabaseError) as e:
  history_error = str(e)
  alert_history_df = pd.DataFrame(
      columns=[
          "server_id",
          "metric",
          "status",
          "started_at",
          "last_seen_at",
          "resolved_at",
          "peak_value",
      ]
  )

forecast_df = build_forecast(df, latest_df)
diagnosis_df = build_local_diagnosis(latest_df, forecast_df)
rack_df = build_rack_layout(latest_df)

csv_data = df.to_csv(index=False).encode("utf-8-sig")
st.sidebar.download_button(
    "下載目前範圍 CSV",
    data=csv_data,
    file_name="server_metrics.csv",
    mime="text/csv",
    use_container_width=True,
)
report_data = build_ops_report(
    df,
    latest_df,
    forecast_df,
    alert_history_df,
    rack_df,
    selected_time_range,
    history_error,
)
st.sidebar.download_button(
    "匯出維運總結報告",
    data=report_data,
    file_name="機房維運總結報告.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    use_container_width=True,
)
latest_data_time = pd.to_datetime(df["timestamp"], errors="coerce").max()
latest_data_label = (
    latest_data_time.strftime("%Y-%m-%d %H:%M:%S")
    if pd.notna(latest_data_time)
    else "無資料"
)
sidebar_status_placeholder = st.sidebar.empty()
if selected_time_range != "即時（最近 5 分鐘）":
  with sidebar_status_placeholder.container():
    st.caption(f"此範圍最新資料時間：{latest_data_label}")
    st.caption(
        f"目前範圍共 {len(df):,} 筆資料・"
        f"{'即時資料每 5 秒更新' if auto_refresh_enabled else '手動更新'}"
    )

def render_live_status_snapshot(write_samples=False):
  try:
    if write_samples:
      write_live_samples()
    live_df = load_data(datetime.now() - timedelta(minutes=5))
  except Exception as e:
    st.error(f"無法重新整理即時資料：{e}")
    return

  if live_df.empty:
    st.info("最近 5 分鐘內沒有監控資料。")
    return

  live_latest_data_time = pd.to_datetime(
      live_df["timestamp"], errors="coerce"
  ).max()
  live_latest_data_label = (
      live_latest_data_time.strftime("%Y-%m-%d %H:%M:%S")
      if pd.notna(live_latest_data_time)
      else "無資料"
  )
  with sidebar_status_placeholder.container():
    st.caption(f"此範圍最新資料時間：{live_latest_data_label}")
    st.caption(
        f"目前範圍共 {len(live_df):,} 筆資料・"
        f"{'即時資料每 5 秒更新' if auto_refresh_enabled else '手動更新'}"
    )

  live_latest_df = (
      live_df.drop_duplicates(subset=["server_id"], keep="first")
      .sort_values("server_id")
  )
  st.subheader("📌 各伺服器最新狀態")
  st.caption(
      f"綠色低於留意門檻；黃色留意、紅色警報。CPU "
      f"{CPU_WARNING_THRESHOLD:g}% / {CPU_ALERT_THRESHOLD:g}%；記憶體 "
      f"{RAM_WARNING_THRESHOLD:g}% / {RAM_ALERT_THRESHOLD:g}%；網路 "
      f"{NETWORK_WARNING_THRESHOLD:g} / {NETWORK_ALERT_THRESHOLD:g} Mbps"
      "（模擬值，上限 500 Mbps）"
  )
  alert_messages = []
  warning_messages = []
  for row in live_latest_df.itertuples():
    cpu_value = float(row.cpu_usage)
    ram_value = float(row.ram_usage)
    bandwidth_value = float(row.network_bandwidth)
    exceeded_metrics = []
    warning_metrics = []
    if cpu_value >= CPU_ALERT_THRESHOLD:
      exceeded_metrics.append(f"CPU {cpu_value:.1f}%")
    elif cpu_value >= CPU_WARNING_THRESHOLD:
      warning_metrics.append(f"CPU {cpu_value:.1f}%")
    if ram_value >= RAM_ALERT_THRESHOLD:
      exceeded_metrics.append(f"記憶體 {ram_value:.1f}%")
    elif ram_value >= RAM_WARNING_THRESHOLD:
      warning_metrics.append(f"記憶體 {ram_value:.1f}%")
    if bandwidth_value >= NETWORK_ALERT_THRESHOLD:
      exceeded_metrics.append(f"網路 {bandwidth_value:.1f} Mbps")
    elif bandwidth_value >= NETWORK_WARNING_THRESHOLD:
      warning_metrics.append(f"網路 {bandwidth_value:.1f} Mbps")
    if exceeded_metrics:
      alert_messages.append(f"{row.server_id}（{'、'.join(exceeded_metrics)}）")
    if warning_metrics:
      warning_messages.append(f"{row.server_id}（{'、'.join(warning_metrics)}）")

  if alert_messages:
    st.error("🚨 紅色警報：" + "；".join(alert_messages))
  if warning_messages:
    st.warning("🟡 資源偏高，請留意：" + "；".join(warning_messages))

  cols = st.columns(len(live_latest_df))
  for i, row in enumerate(live_latest_df.itertuples()):
    with cols[i]:
      cpu_value = float(row.cpu_usage)
      ram_value = float(row.ram_usage)
      bandwidth_value = float(row.network_bandwidth)
      cpu_status = metric_status(
          cpu_value, CPU_WARNING_THRESHOLD, CPU_ALERT_THRESHOLD
      )
      ram_status = metric_status(
          ram_value, RAM_WARNING_THRESHOLD, RAM_ALERT_THRESHOLD
      )
      network_status = metric_status(
          bandwidth_value,
          NETWORK_WARNING_THRESHOLD,
          NETWORK_ALERT_THRESHOLD,
      )
      server_name = escape(str(row.server_id))
      st.markdown(
          f"""
          <div class="server-card">
              <div class="server-card-title">{server_name}</div>
              <div class="server-reading">
                  <span>CPU 使用率</span>
                  <strong class="{cpu_status}">{cpu_value:.1f}%</strong>
              </div>
              <div class="server-reading">
                  <span>記憶體使用率</span>
                  <strong class="{ram_status}">{ram_value:.1f}%</strong>
              </div>
              <div class="server-reading">
                  <span>網路頻寬（模擬）</span>
                  <strong class="{network_status}">{bandwidth_value:.1f} Mbps</strong>
              </div>
          </div>
          """,
          unsafe_allow_html=True,
      )
  st.caption(
      f"即時資料更新時間：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}・"
      "每 5 秒自動更新"
  )


def render_live_status():
  if not auto_refresh_enabled:
    render_live_status_snapshot()
    return

  live_status_placeholder = st.empty()
  while True:
    with live_status_placeholder.container():
      render_live_status_snapshot(write_samples=True)
    time.sleep(5)


(
    overview_tab,
    forecast_tab,
    rack_tab,
    alert_tab,
    trend_tab,
    raw_tab,
) = st.tabs(
    [
        "📊 即時總覽",
        "🔮 趨勢預估",
        "🗄️ 機櫃配置",
        "🚨 警報紀錄",
        "📈 效能趨勢",
        "🧾 原始資料",
    ]
)

with overview_tab:
  if history_error:
    st.warning(f"警報歷史無法保存或讀取，請確認 MySQL 權限：{history_error}")

  if selected_time_range == "即時（最近 5 分鐘）":
    render_live_status()
  elif df.empty:
    st.info("所選時間範圍內沒有監控資料。")
  else:
    st.subheader("📌 各伺服器最新狀態")
    st.caption(
        f"綠色低於留意門檻；黃色留意、紅色警報。CPU "
        f"{CPU_WARNING_THRESHOLD:g}% / {CPU_ALERT_THRESHOLD:g}%；記憶體 "
        f"{RAM_WARNING_THRESHOLD:g}% / {RAM_ALERT_THRESHOLD:g}%；網路 "
        f"{NETWORK_WARNING_THRESHOLD:g} / {NETWORK_ALERT_THRESHOLD:g} Mbps"
        "（模擬值，上限 500 Mbps）"
    )
    alert_messages = []
    warning_messages = []
    for row in latest_df.itertuples():
      cpu_value = float(row.cpu_usage)
      ram_value = float(row.ram_usage)
      bandwidth_value = float(row.network_bandwidth)
      exceeded_metrics = []
      warning_metrics = []
      if cpu_value >= CPU_ALERT_THRESHOLD:
        exceeded_metrics.append(f"CPU {cpu_value:.1f}%")
      elif cpu_value >= CPU_WARNING_THRESHOLD:
        warning_metrics.append(f"CPU {cpu_value:.1f}%")
      if ram_value >= RAM_ALERT_THRESHOLD:
        exceeded_metrics.append(f"記憶體 {ram_value:.1f}%")
      elif ram_value >= RAM_WARNING_THRESHOLD:
        warning_metrics.append(f"記憶體 {ram_value:.1f}%")
      if bandwidth_value >= NETWORK_ALERT_THRESHOLD:
        exceeded_metrics.append(f"網路 {bandwidth_value:.1f} Mbps")
      elif bandwidth_value >= NETWORK_WARNING_THRESHOLD:
        warning_metrics.append(f"網路 {bandwidth_value:.1f} Mbps")
      if exceeded_metrics:
        alert_messages.append(f"{row.server_id}（{'、'.join(exceeded_metrics)}）")
      if warning_metrics:
        warning_messages.append(f"{row.server_id}（{'、'.join(warning_metrics)}）")

    if alert_messages:
      st.error(
          "🚨 紅色警報："
          + "；".join(alert_messages)
      )
    if warning_messages:
      st.warning("🟡 資源偏高，請留意：" + "；".join(warning_messages))

    range_start_label = (
        start_time.strftime("%Y-%m-%d %H:%M:%S")
        if start_time
        else "最早資料"
    )
    st.caption(
        f"目前顯示：{selected_time_range}｜"
        f"{range_start_label} ～ {range_end.strftime('%Y-%m-%d %H:%M:%S')}｜"
        f"共 {len(df):,} 筆資料"
    )
    history_summary = build_history_summary(df)
    alert_event_count = (
        load_alert_event_count(start_time) if not history_error else None
    )
    kpi_columns = st.columns(4)
    kpi_columns[0].metric(
        "整體正常比例", f"{history_summary['normal_ratio']:.1f}%"
    )
    kpi_columns[1].metric("黃色留意筆數", f"{history_summary['warning_count']:,}")
    kpi_columns[2].metric(
        "紅色警報事件",
        f"{alert_event_count:,}" if alert_event_count is not None else "無法讀取",
    )
    kpi_columns[3].metric("資料筆數", f"{len(df):,}")
    st.caption("各伺服器平均值、峰值與異常次數")
    st.dataframe(
        history_summary["server_summary"],
        use_container_width=True,
        hide_index=True,
    )
    if selected_time_range == "全部歷史":
      status_list = df[
          [
              "server_id",
              "timestamp",
              "cpu_usage",
              "ram_usage",
              "network_bandwidth",
          ]
      ].copy()
      status_list = status_list.head(100)
      status_list["timestamp"] = pd.to_datetime(
          status_list["timestamp"], errors="coerce"
      ).dt.strftime("%Y-%m-%d %H:%M:%S")
      status_list["CPU 狀態"] = status_list["cpu_usage"].map(
          lambda value: (
              "警報"
              if value >= CPU_ALERT_THRESHOLD
              else "留意"
              if value >= CPU_WARNING_THRESHOLD
              else "正常"
          )
      )
      status_list["記憶體狀態"] = status_list["ram_usage"].map(
          lambda value: (
              "警報"
              if value >= RAM_ALERT_THRESHOLD
              else "留意"
              if value >= RAM_WARNING_THRESHOLD
              else "正常"
          )
      )
      status_list["網路狀態"] = status_list["network_bandwidth"].map(
          lambda value: (
              "警報"
              if value >= NETWORK_ALERT_THRESHOLD
              else "留意"
              if value >= NETWORK_WARNING_THRESHOLD
              else "正常"
          )
      )
      status_list = status_list.rename(
          columns={
              "server_id": "伺服器",
              "timestamp": "資料時間",
              "cpu_usage": "CPU 使用率 (%)",
              "ram_usage": "記憶體使用率 (%)",
              "network_bandwidth": "網路頻寬 (Mbps)",
          }
      )
      st.dataframe(
          status_list,
          use_container_width=True,
          hide_index=True,
      )
      st.caption(
          "全部歷史列表僅顯示最新 100 筆；完整資料請至「原始資料」分頁查看。"
      )

with forecast_tab:
  st.subheader("🔮 負載趨勢預估")
  st.caption(
      "以最近 1 小時的每分鐘平均值線性外推未來 15 分鐘；"
      "這是實驗性統計估算，不是訓練型 AI 模型。"
  )
  if forecast_df.empty:
    st.info("目前沒有足夠的監控資料可供預估。")
  else:
    predicted_alerts = forecast_df.loc[
        forecast_df["趨勢預警"].str.contains("預計超標", na=False), "伺服器"
    ].tolist()
    if predicted_alerts:
      st.warning(
          f"趨勢預警：預估 {', '.join(predicted_alerts)} 在 15 分鐘內可能超過 "
          f"CPU {CPU_ALERT_THRESHOLD:g}%、記憶體 {RAM_ALERT_THRESHOLD:g}% 紅色警報門檻。"
      )
    st.dataframe(forecast_df, use_container_width=True, hide_index=True)

  st.subheader("🤖 本機 AI 診斷")
  st.caption(
      f"根據最新 CPU、記憶體使用率與 15 分鐘趨勢進行規則式判讀；"
      "不會將監控資料傳送至外部 AI。警戒門檻為 "
      f"CPU {CPU_WARNING_THRESHOLD:g}% / {CPU_ALERT_THRESHOLD:g}%、"
      f"記憶體 {RAM_WARNING_THRESHOLD:g}% / {RAM_ALERT_THRESHOLD:g}%。"
      "診斷結果僅供維運參考。"
  )
  if diagnosis_df.empty:
    st.info("目前沒有監控資料可供診斷。")
  else:
    st.dataframe(diagnosis_df, use_container_width=True, hide_index=True)

with rack_tab:
  st.subheader("🗄️ 實體機房機櫃配置")
  st.caption("示意配置：Rack A，server_01 至 server_05 對應 U42 至 U38。")
  rack_html = ['<div class="rack-shell"><div class="rack-heading">RACK A</div>']
  for _, row in rack_df.iterrows():
    if row["狀態"] == "警戒":
      row_class = "rack-unit rack-unit-alert"
    elif row["狀態"] == "留意":
      row_class = "rack-unit rack-unit-warning"
    else:
      row_class = "rack-unit"
    if row["狀態"] == "無資料":
      readings = "目前無監控資料"
    else:
      readings = (
          f"CPU {row['CPU (%)']:.1f}%　·　記憶體 "
          f"{row['記憶體 (%)']:.1f}%　·　網路頻寬 "
          f"{row['網路頻寬 (Mbps，模擬)']:.1f} Mbps　·　{row['狀態']}"
      )
    rack_html.append(
        f"""
        <div class="{row_class}">
            <span class="rack-position">{escape(str(row['U 位']))}</span>
            <span class="rack-server">{escape(str(row['伺服器']))}</span>
            <span class="rack-reading">{escape(readings)}</span>
        </div>
        """
    )
  rack_html.append("</div>")
  st.markdown("".join(rack_html), unsafe_allow_html=True)
  st.dataframe(rack_df, use_container_width=True, hide_index=True)

with alert_tab:
  st.subheader("🧾 異常事件與歷史警報")
  st.caption(
      "持續超標會更新同一事件，恢復正常後標記解除；列表顯示最近 200 筆。"
  )
  if history_error:
    st.error(f"警報歷史無法保存或讀取，請確認 MySQL 權限：{history_error}")
  elif alert_history_df.empty:
    st.info("目前尚無警報紀錄。")
  else:
    st.dataframe(alert_history_df, use_container_width=True, hide_index=True)

with trend_tab:
  st.subheader("📈 效能趨勢比較")
  if df.empty:
    st.info("所選時間範圍內沒有可繪製的監控資料。")
  else:
    chart_controls = st.columns(2)
    server_options = sorted(df["server_id"].dropna().unique().tolist())
    metric_options = {
        "CPU 使用率 (%)": "cpu_usage",
        "記憶體使用率 (%)": "ram_usage",
        "網路頻寬（模擬，Mbps）": "network_bandwidth",
    }
    with chart_controls[0]:
      selected_servers = st.multiselect(
          "選擇伺服器（可多選）",
          server_options,
          default=server_options[:1],
      )
    with chart_controls[1]:
      selected_metric = st.selectbox(
          "選擇監控指標", list(metric_options.keys())
      )

    if selected_servers:
      metric_column = metric_options[selected_metric]
      chart_df = df.loc[
          df["server_id"].isin(selected_servers),
          ["timestamp", "server_id", metric_column],
      ].copy()
      chart_df["timestamp"] = pd.to_datetime(chart_df["timestamp"])
      if selected_time_range in ("過去 24 小時", "全部歷史"):
        chart_df = (
            chart_df.set_index("timestamp")
            .groupby("server_id")[metric_column]
            .resample("1h")
            .agg(["mean", "max"])
            .reset_index()
        )
        chart_df = chart_df.rename(
            columns={
                "mean": f"{selected_metric} 平均",
                "max": f"{selected_metric} 峰值",
            }
        )
        chart_df = chart_df.pivot(
            index="timestamp",
            columns="server_id",
            values=[f"{selected_metric} 平均", f"{selected_metric} 峰值"],
        )
        chart_df.columns = [
            f"{server} - {stat}" for stat, server in chart_df.columns
        ]
        chart_df = chart_df.reset_index()
        chart_caption = f"{selected_time_range}・每小時平均與峰值"
      else:
        chart_df = chart_df.sort_values("timestamp").rename(
            columns={metric_column: selected_metric}
        )
        chart_caption = f"{selected_time_range}・每 5 秒自動更新"
      st.caption(
          f"{chart_caption}・{selected_metric}"
      )
      if selected_time_range in ("過去 24 小時", "全部歷史"):
        st.line_chart(
            chart_df,
            x="timestamp",
            y=[column for column in chart_df.columns if column != "timestamp"],
            height=360,
        )
      else:
        st.area_chart(
            chart_df,
            x="timestamp",
            y=selected_metric,
            color="server_id",
            stack=False,
            height=360,
        )
    else:
      st.info("請至少選擇一台伺服器以檢視趨勢。")

with raw_tab:
  st.subheader("🧾 原始監控資料")
  raw_page_size = 50
  raw_server_options = ["全部伺服器"] + sorted(
      df["server_id"].dropna().unique().tolist()
  )
  raw_server = st.selectbox("伺服器篩選", raw_server_options)
  selected_raw_server = None if raw_server == "全部伺服器" else raw_server
  raw_total, raw_df = load_data_page(
      start_time,
      1,
      raw_page_size,
      selected_raw_server,
  )
  raw_page_count = max(1, (raw_total + raw_page_size - 1) // raw_page_size)
  raw_page = st.number_input(
      "頁碼",
      min_value=1,
      max_value=raw_page_count,
      value=1,
      step=1,
  )
  if raw_page > 1:
    raw_total, raw_df = load_data_page(
        start_time,
        int(raw_page),
        raw_page_size,
        selected_raw_server,
    )
  st.caption(
      f"共 {raw_total:,} 筆・每頁 {raw_page_size} 筆・第 {raw_page} / {raw_page_count} 頁"
  )
  if raw_df.empty:
    st.info("目前範圍沒有原始資料。")
  else:
    st.dataframe(raw_df, use_container_width=True, hide_index=True)
