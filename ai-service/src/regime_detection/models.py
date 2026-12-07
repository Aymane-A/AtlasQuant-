"""Diagonal Gaussian HMM: scaled Baum-Welch training, forward-only inference."""
import numpy as np
from sklearn.cluster import KMeans
from scipy.special import logsumexp


def resets(index):
    return np.r_[True, np.diff(index.as_unit('ns').asi8) != 86400 * 10**9]


class GaussianModel:
    def __init__(self, states, kind='hmm', seed=42, floor=.02):
        if states < 2 or kind not in ('hmm', 'kmeans'):
            raise ValueError('Invalid model')
        self.states, self.kind, self.seed, self.floor = states, kind, seed, floor

    def emission(self, x):
        return -.5 * (np.log(2*np.pi*self.var)[None,:,:]
                      + (x[:,None,:]-self.mean[None,:,:])**2/self.var[None,:,:]).sum(axis=2)

    def forward(self, x, reset=None, prior=None):
        if not len(x) or not np.isfinite(x).all():
            raise ValueError('Empty or invalid observations')
        reset = np.zeros(len(x), dtype=bool) if reset is None else reset
        loge = self.emission(x)
        offset = loge.max(axis=1)
        e = np.exp(loge-offset[:,None])
        a, scales = np.empty_like(e), np.empty(len(x))
        p = self.start if prior is None else prior @ self.trans
        for t in range(len(x)):
            if reset[t]:
                p = self.start
            if self.kind == 'kmeans':
                p = self.start
            row = p*e[t]
            scales[t] = max(row.sum(), 1e-300)
            a[t] = row/scales[t]
            p = a[t] @ self.trans
        return a, float(np.sum(np.log(scales)+offset)), (e, scales)

    def fit(self, x, reset, iterations=60, tolerance=1e-4):
        if len(x) < 10*self.states or not np.isfinite(x).all():
            raise ValueError('Insufficient or invalid training data')
        km = KMeans(self.states, random_state=self.seed, n_init=5).fit(x)
        self.mean = km.cluster_centers_
        self.var = np.array([np.maximum(x[km.labels_ == k].var(axis=0), self.floor)
                             for k in range(self.states)])
        self.start = np.ones(self.states)/self.states
        self.trans = .9*np.eye(self.states)+.1/self.states
        self.history = []
        self.converged = self.kind == 'kmeans'
        if self.kind == 'kmeans':
            # Spherical, common variance yields distance-based soft assignments.
            self.var[:] = max(float(((x-self.mean[km.labels_])**2).mean()), self.floor)
            self.trans[:] = 1/self.states
            return self
        for _ in range(iterations):
            a, ll, (e, scales) = self.forward(x, reset)
            self.history.append(ll)
            if len(self.history)>1 and abs(ll-self.history[-2])/len(x)<tolerance:
                self.converged = True
                break
            b = np.ones_like(a)
            counts = np.full((self.states,self.states), 1e-3)
            for t in range(len(x)-2,-1,-1):
                if not reset[t+1]:
                    b[t] = self.trans @ (e[t+1]*b[t+1])/scales[t+1]
                    xi = a[t,:,None]*self.trans*(e[t+1]*b[t+1])[None,:]
                    counts += xi/max(xi.sum(),1e-300)
            g = a*b
            g /= g.sum(axis=1,keepdims=True)
            weight = g.sum(axis=0)+1e-10
            self.mean = (g.T @ x)/weight[:,None]
            self.var = np.maximum((g.T @ (x*x))/weight[:,None]-self.mean**2, self.floor)
            self.trans = counts/counts.sum(axis=1,keepdims=True)
            self.start = g[reset].sum(axis=0)+1e-3
            self.start /= self.start.sum()
        return self

    def dict(self):
        return {**{k:getattr(self,k) for k in ('states','kind','seed','floor','history','converged')},
                **{k:getattr(self,k).tolist() for k in ('mean','var','start','trans')}}

    @classmethod
    def restore(cls,d):
        obj = cls(d['states'],d['kind'],d['seed'],d['floor'])
        for k,v in d.items():
            setattr(obj,k,np.asarray(v) if k in ('mean','var','start','trans') else v)
        return obj


def cusum(values, mean, std, threshold=5., drift=.5):
    """Causal two-sided standardized return CUSUM; alarms, not regime labels."""
    up = down = 0.
    alarms = []
    for value in values:
        z = (value-mean)/max(std,1e-8)
        up, down = max(0.,up+z-drift), min(0.,down+z+drift)
        alarm = up > threshold or down < -threshold
        alarms.append(alarm)
        if alarm:
            up = down = 0.
    return np.array(alarms)
