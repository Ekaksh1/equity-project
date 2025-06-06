from yfinance_data.equities import EquityTicker
import pandas as pd
import yfinance as yf
import humanize
from pathlib import Path
from tqdm import tqdm

from global_constants import PROCESS_DATA_FILE_PATH

csv_file_path = r'C:\Users\ekaks\OneDrive\Documents\equity project\MW-NIFTY-TOTAL-MARKET-04-Jun-2025.csv'

# Read the CSV file
df = pd.read_csv(csv_file_path)
columns = df.columns.tolist()
columns = [col.replace('\n', '').strip() for col in columns]
df.columns = columns

filtered_symbols = []
for index, row in tqdm(df.iterrows(), desc="Processing symbols", total=len(df)):
    symbol = row['SYMBOL']
    ticker = EquityTicker(symbol=symbol)
    # ignore if mcap is less than 50 billion (5000 crores)
    if ticker.market_capitalization < 50e9:
        continue
    filtered_symbols.append(ticker.model_dump(mode='json'))

filtered_df = pd.DataFrame(filtered_symbols)
filtered_df.to_excel(PROCESS_DATA_FILE_PATH, index=False)



