import numpy as np
from .config import LABELS


def label_states(frame, probabilities, minimum=30):
    """Training-only state profiles; HAC uncertainty on state-conditioned returns."""
    states = probabilities.argmax(axis=1)
    high = float(frame.volatility.quantile(.75))
    profiles = []
    for k in range(probabilities.shape[1]):
        mask = states == k
        n = int(mask.sum())
        profile = {'state':k,'days':n,'label':'Unknown'}
        if n:
            sub = frame.iloc[np.flatnonzero(mask)]
            profile['features'] = {c:float(sub[c].mean()) for c in frame}
            # Influence sequence retains calendar order, with zero outside state.
            mu = float(sub['return'].mean())
            u = np.where(mask, frame['return'].to_numpy()-mu, 0.)
            variance = float(u @ u)
            for lag in range(1,8):
                variance += 2*(1-lag/8)*float(u[lag:] @ u[:-lag])
            se = np.sqrt(max(variance,0))/n
            lo, hi = mu-1.96*se, mu+1.96*se
            profile['return_hac95'] = [lo,hi]
            if n >= minimum:
                if sub.volatility.mean() >= high:
                    profile['label'] = 'High Volatility Market'
                elif lo > 0 and sub.momentum.mean() > 0 and sub.trend.mean() > 0:
                    profile['label'] = 'Bull Market'
                elif hi < 0 and sub.momentum.mean() < 0 and sub.trend.mean() < 0:
                    profile['label'] = 'Bear Market'
                elif abs(sub.trend.mean()) < .2 and lo <= 0 <= hi:
                    profile['label'] = 'Sideways Market'
        profiles.append(profile)
    return profiles


def classify(probabilities, profiles, confidence=.6):
    p = np.zeros((len(probabilities),len(LABELS)))
    for profile in profiles:
        p[:,LABELS.index(profile['label'])] += probabilities[:,profile['state']]
    labels = np.array(LABELS)[p.argmax(axis=1)]
    labels[p.max(axis=1)<confidence] = 'Unknown'
    return labels, p
