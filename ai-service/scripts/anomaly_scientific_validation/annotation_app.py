import streamlit as st
import pandas as pd
import os
from pathlib import Path
st.title('AtlasQuant — blinded pilot annotation')
source=Path(os.environ['ANNOTATION_INPUT']); output=Path(os.environ['ANNOTATION_OUTPUT'])
d=pd.read_csv(source); d['timestamp']=pd.to_datetime(d.timestamp,utc=True)
if len(d)<169: st.error('Need at least 169 rows'); st.stop()
i=st.number_input('Target row',168,len(d)-1,168,step=1)
w=d.iloc[i-168:i+1].set_index('timestamp'); st.write(str(d.timestamp.iloc[i])); st.line_chart(w[['open','high','low','close']]); st.bar_chart(w.volume)
st.dataframe(w.tail(12)); label=st.radio('Label',[-1,0,1],format_func=lambda x:{-1:'Uncertain',0:'Normal',1:'Anomaly'}[x]); reason=st.text_area('Rationale / type')
if st.button('Save annotation'):
    old=pd.read_csv(output) if output.exists() else pd.DataFrame(columns=['timestamp','label','reason'])
    ts=d.timestamp.iloc[i].isoformat()
    if ts in old.timestamp.values: st.error('Already annotated; no overwrite')
    elif not reason.strip(): st.error('Rationale required')
    else:
        pd.DataFrame([{'timestamp':ts,'label':label,'reason':reason}]).to_csv(output,mode='a',header=not output.exists(),index=False); st.success('Saved')
