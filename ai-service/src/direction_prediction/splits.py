import pandas as pd

def folds(index):
    bounds=pd.date_range('2023-01-01', periods=6, freq='6MS', tz='UTC')
    for i,(a,b) in enumerate(zip(bounds[:-1],bounds[1:]),1):
        # Candle-open timestamps; target candle must precede embargo boundary.
        yield i, (index+pd.Timedelta(hours=28)<a), ((index>=a)&(index+pd.Timedelta(hours=4)<b))
