import numpy as np
import pandas as pd


def build(bars):
    c = bars.close
    r = np.log(c / c.shift(1))
    out = pd.DataFrame(index=bars.index)
    out['return'] = r
    out['volatility'] = r.rolling(7).std(ddof=1)
    out['momentum'] = r.rolling(7).sum()
    out['trend'] = out.momentum / r.abs().rolling(7).sum().replace(0, np.nan)
    out['range'] = ((bars.high - bars.low) / c).rolling(7).mean()
    out['volume_change'] = np.log(bars.volume / bars.volume.shift(1))
    out['drawdown'] = c / c.rolling(28).max() - 1
    out['mean_return'] = r.rolling(28).mean()
    return out.replace([np.inf, -np.inf], np.nan).dropna()


class Transform:
    def fit(self, x, quantile=.01):
        self.low, self.high = np.quantile(x, [quantile, 1-quantile], axis=0)
        clipped = np.clip(x, self.low, self.high)
        self.mean = clipped.mean(axis=0)
        self.scale = np.maximum(clipped.std(axis=0), 1e-8)
        return self

    def apply(self, x):
        if not np.isfinite(x).all():
            raise ValueError('Nonfinite features')
        return (np.clip(x, self.low, self.high) - self.mean) / self.scale

    def dict(self):
        return {k: getattr(self, k).tolist() for k in ('low','high','mean','scale')}

    @classmethod
    def restore(cls, d):
        obj = cls()
        for k, v in d.items():
            setattr(obj, k, np.asarray(v))
        return obj
