from yfinance_data.equities import EquityTicker
import pandas as pd
import yfinance as yf
import humanize
from pathlib import Path
from tqdm import tqdm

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
    

# Save the filtered symbols to a new excel file
output_file_path = Path(Path().absolute(), 'data', 'filtered_symbols.xlsx').absolute()
print(f"Filtered symbols will be saved to: {output_file_path}")

filtered_df = pd.DataFrame(filtered_symbols)
filtered_df.to_excel(output_file_path, index=False)



