import numpy as np

def classical_scores(features):
    past=features.shift(1); mean=past.rolling(720,min_periods=360).mean(); sd=past.rolling(720,min_periods=360).std().replace(0,np.nan)
    return ((features-mean)/sd).abs().max(axis=1,skipna=False)

def calibrate(scores):
    x=scores.dropna()
    if len(x)<1000: raise ValueError('Insufficient calibration rows')
    return float(x.quantile(.99))
