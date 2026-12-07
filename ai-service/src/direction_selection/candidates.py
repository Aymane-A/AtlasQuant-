import numpy as np
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from src.direction_prediction.models import candidate

CLASSES=np.array([-1,0,1])

def decisions(q):
    # Fixed directional threshold, not optimized on selection data.
    j=np.argmax(q[:,[0,2]],axis=1)
    return np.where(q[np.arange(len(q)),2*j]>=.30,CLASSES[2*j],0)

def predict(x,y,z):
    if set(y)!=set(CLASSES): raise ValueError('Missing training class')
    m=candidate().fit(x,y); q=m.predict_proba(z)
    weighted=candidate().set_params(class_weight='balanced').fit(x,y)
    move=candidate().fit(x,(y!=0).astype(int))
    direction=candidate().fit(x.loc[y!=0],y.loc[y!=0])
    a=move.predict_proba(z)[:,1]; b=direction.predict_proba(z)
    h=np.column_stack((a*b[:,0],1-a,a*b[:,1]))
    lr=make_pipeline(StandardScaler(),LogisticRegression(class_weight='balanced',max_iter=2000,random_state=42)).fit(x,y)
    out={'C1':(m.predict(z),q),'C2':(weighted.predict(z),weighted.predict_proba(z)), 'C3':(decisions(q),q),'C4':(CLASSES[h.argmax(axis=1)],h),'C5':(lr.predict(z),lr.predict_proba(z))}
    for p,q in out.values():
        if not np.isfinite(q).all() or (q<0).any() or not np.allclose(q.sum(axis=1),1): raise ValueError('Invalid probabilities')
    return out
