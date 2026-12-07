import numpy as np
from sklearn.metrics import matthews_corrcoef,balanced_accuracy_score,f1_score,log_loss,confusion_matrix

def evaluate(y,p,proba=None):
    out={'mcc':float(matthews_corrcoef(y,p)), 'balanced_accuracy':float(balanced_accuracy_score(y,p)), 'macro_f1':float(f1_score(y,p,labels=[-1,0,1],average='macro',zero_division=0)), 'confusion':confusion_matrix(y,p,labels=[-1,0,1]).tolist()}
    if proba is not None:
        out.update(log_loss=float(log_loss(y,proba,labels=[-1,0,1])),brier=float(np.mean(np.sum((proba-(np.asarray(y)[:,None]==np.array([-1,0,1])))**2,axis=1))))
    return out
