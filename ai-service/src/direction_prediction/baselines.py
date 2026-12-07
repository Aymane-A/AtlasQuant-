import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
CLASSES=np.array([-1,0,1])

def predict_baselines(x,y,z,threshold):
    prior=np.array([(y==c).mean() for c in CLASSES])
    if min(prior)<=0: raise ValueError('Missing training class')
    n=len(z)
    momentum=np.select([z.ret_4>threshold,z.ret_4< -threshold],[1,-1],default=0)
    lr=make_pipeline(StandardScaler(),LogisticRegression(max_iter=2000,random_state=42))
    lr.fit(x,y)
    return {'B0':(np.zeros(n,dtype=int),None),'B1':(np.full(n,CLASSES[prior.argmax()]),np.tile(prior,(n,1))), 'B2':(momentum,None),'B3':(lr.predict(z),lr.predict_proba(z))}
