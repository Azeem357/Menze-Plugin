"""Step 1: turn online_retail_II.xlsx into daily revenue (daily.pkl). Run this first."""
import pandas as pd

sheets = pd.read_excel('online_retail_II.xlsx', sheet_name=None)       # both years
df = pd.concat(sheets.values(), ignore_index=True).drop_duplicates()   # the 2 sheets overlap
df['Invoice'] = df['Invoice'].astype(str)
code = df['StockCode'].astype(str).str.upper()
non_product = code.isin(['POST', 'DOT', 'M', 'C2', 'BANK CHARGES', 'AMAZONFEE', 'ADJUST', 'ADJUST2',
                         'TEST001', 'TEST002', 'D', 'S', 'B', 'CRUK', 'PADS', 'GIFT']) | code.str.startswith('GIFT_')
keep = (~df['Invoice'].str.startswith('C') & ~non_product
        & (df['Quantity'] > 0) & (df['Price'] > 0) & (df['Quantity'] < 50000))
clean = df[keep].copy()
clean['Revenue'] = clean['Quantity'] * clean['Price']
daily = clean.set_index('InvoiceDate')['Revenue'].resample('D').sum()[:'2011-12-08']
daily.to_pickle('daily.pkl')
print(f'{len(daily)} days, {daily.index.min().date()} to {daily.index.max().date()}')
