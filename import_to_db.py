import pandas as pd
from sqlalchemy import create_engine

# 1. 讀取剛剛生成的 Excel 檔案
df = pd.read_excel('server_metrics_simulation.xlsx')

# 2. 建立 MySQL 資料庫連線 (請將 your_password 換成你的 MySQL 密碼)
engine = create_engine('mysql+pymysql://root:ab246800@localhost:3306/monitoring_db')

# 3. 把資料寫入 MySQL 資料庫
df.to_sql('server_metrics', engine, if_exists='append', index=False)

print("🚀 成功將 Excel 資料全部匯入 MySQL 資料庫！")