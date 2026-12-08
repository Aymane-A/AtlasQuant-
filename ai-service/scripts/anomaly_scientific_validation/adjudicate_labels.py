import pandas as pd
from inter_rater_agreement import read_labels
import argparse
if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('reviewer1'); p.add_argument('reviewer2'); p.add_argument('output'); p.add_argument('--adjudicator'); a=p.parse_args()
    d=pd.concat([read_labels(a.reviewer1).rename('a'),read_labels(a.reviewer2).rename('b')],axis=1)
    d['label']=d.a.where(d.a.eq(d.b),-1).fillna(-1).astype(int)
    if a.adjudicator:
        third=read_labels(a.adjudicator); mask=d.a.notna() & d.b.notna() & d.a.ne(d.b); d.loc[mask,'label']=third.reindex(d.index[mask]).fillna(-1).astype(int)
    d.to_csv(a.output,mode='x')
