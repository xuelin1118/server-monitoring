import random
import time
from datetime import datetime

import mysql.connector
import streamlit as st

SERVER_IDS = [f"server_{number:02d}" for number in range(1, 6)]
INSERT_METRICS_QUERY = """
    INSERT INTO server_metrics
        (`timestamp`, server_id, cpu_usage, ram_usage, network_bandwidth)
    VALUES (%s, %s, %s, %s, %s)
"""


def main():
    db_config = dict(st.secrets["mysql"])
    print("模擬資料更新已啟動；按 Ctrl+C 可停止。")

    while True:
        timestamp = datetime.now().replace(microsecond=0)
        records = [
            (
                timestamp,
                server_id,
                round(random.uniform(10.0, 90.0), 2),
                round(random.uniform(30.0, 85.0), 2),
                round(random.uniform(50.0, 500.0), 2),
            )
            for server_id in SERVER_IDS
        ]

        connection = mysql.connector.connect(**db_config)
        try:
            cursor = connection.cursor()
            try:
                cursor.executemany(INSERT_METRICS_QUERY, records)
                connection.commit()
            finally:
                cursor.close()
        finally:
            connection.close()

        print(f"[{timestamp}] 已寫入 {len(records)} 筆模擬資料。")
        time.sleep(5)


if __name__ == "__main__":
    main()
