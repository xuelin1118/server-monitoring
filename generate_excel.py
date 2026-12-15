import pandas as pd
import numpy as np
from datetime import datetime, timedelta

# 設定參數：5 台伺服器
servers = [f'Server-0{i}' for i in range(1, 6)] 
start_time = datetime.now() - timedelta(hours=1) # 模擬過去 1 小時的資料
interval_seconds = 5 # 每 5 秒一筆
total_steps = int(3600 / interval_seconds) # 1 小時共 720 筆

data = []

for step in range(total_steps):
    current_time = start_time + timedelta(seconds=step * interval_seconds)
    for server in servers:
        # 隨機產生合理的監控數據
        cpu = round(np.random.uniform(15.0, 85.0), 2)
        ram = round(np.random.uniform(30.0, 90.0), 2)
        net_in = round(np.random.uniform(10.0, 100.0), 2)
        net_out = round(np.random.uniform(20.0, 200.0), 2)
        
        data.append({
            'timestamp': current_time.strftime('%Y-%m-%d %H:%M:%S'),
            'server_id': server,
            'cpu_usage': cpu,
            'ram_usage': ram,
            'network_in_mbps': net_in,
            'network_out_mbps': net_out
        })

df = pd.DataFrame(data)
# 導出為 Excel 檔案
df.to_excel('server_metrics_simulation.xlsx', index=False)
print("✅ Excel 模擬數據 (server_metrics_simulation.xlsx) 已成功產生！")