import numpy as np
import pandas as pd
from .config import HORIZON, COST_FLOOR, VOL_MULTIPLIER, VOL_WINDOW

def build_labels(x):
    p = np.log(x.close)
    tau = (VOL_MULTIPLIER*np.sqrt(HORIZON)*p.diff().rolling(VOL_WINDOW).std()).clip(lower=COST_FLOOR)
    future = p.shift(-HORIZON)-p
    complete = x.close.notna().rolling(HORIZON+1).sum().shift(-HORIZON).eq(HORIZON+1)
    valid = complete & tau.notna() & future.notna()
    y = pd.Series(pd.NA,index=x.index,dtype='Int8')
    y.loc[valid] = np.select([future[valid]>tau[valid],future[valid]<-tau[valid]],[1,-1],default=0)
    return pd.DataFrame({'target':y,'threshold':tau,'future_return':future.where(complete)})
