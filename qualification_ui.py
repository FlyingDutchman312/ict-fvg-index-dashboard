"""Authenticated, read-only qualification view. No execution controls."""
import time
import requests
import streamlit as st
import pandas as pd

@st.cache_data(ttl=60,show_spinner=False)
def load_qualification(url,key):
    headers={'apikey':key}
    if not key.startswith('sb_secret_'):headers['Authorization']='Bearer '+key
    r=requests.get(url+'/rest/v1/futures_runtime_health',headers=headers,
        params={'component':'eq.futures-data','select':'observed_at,evidence','limit':'1'},
        timeout=8,allow_redirects=False)
    if r.status_code!=200:raise ValueError('report unavailable')
    rows=r.json()
    return rows[0].get('evidence',{}).get('qualification') if len(rows)==1 else None

def render_qualification(url,key):
    st.subheader('MES / MNQ — Research qualification leaderboard')
    st.caption('Statistical evidence only. No broker orders, no demo activation, no automatic promotion.')
    try: report=load_qualification(url,key)
    except (ValueError,requests.RequestException,TypeError,KeyError):
        st.warning('Qualification report unavailable. No eligibility is inferred.')
        return
    if not isinstance(report,dict) or report.get('version')!=1 or report.get('execution_authorized') is not False:
        st.info('Awaiting verified aggregate publication from the research worker.')
        return
    stamp=report.get('as_of_ms')
    if type(stamp) is not int:
        st.warning('Invalid report timestamp.')
        return
    age=int(time.time()*1000)-stamp
    if not 0<=age<=300000:
        st.warning('Qualification evidence is stale or future-dated. Historical results only.')
    rows=report.get('rows',[])
    expected={(s,m) for s in ('MES','MNQ') for m in ('trade','candle','hybrid')}
    if len(rows)!=6 or {(r.get('instrument'),r.get('model')) for r in rows}!=expected:
        st.warning('Incomplete model coverage.')
        return
    st.caption(f"Retained session checkpoints: {report.get('checkpoint_count',0)} · rolling evidence window: 14 days")
    table=[]
    for r in rows:
        c=r['checks']
        def metric(name):
            d=c.get(name,{})
            rate=d.get('rate')
            return '—' if rate is None else f"{rate:.1%} ({d['success']}/{d['total']})"
        table.append({'Instrument':r['instrument'],'Model':r['model'],'Gates':f"{r['passed']}/{r['total']}",
            'REST/trade':metric('rest_trade_agreement'),'Freshness':metric('trade_freshness'),
            'Candle':metric('candle_agreement'),'Hybrid':metric('hybrid_agreement'),
            'Research status':'Historical / stale' if not 0<=age<=300000 else 'Statistical gates met' if r['statistical_pass'] else 'Not qualified',
            'Execution':'Disabled'})
    st.dataframe(pd.DataFrame(table),hide_index=True,use_container_width=True)
    for r in rows:
        with st.expander(r['instrument']+' '+r['model'].title()+' — gate details'):
            st.dataframe(pd.DataFrame([dict(gate=k,**v) for k,v in r['checks'].items()]),hide_index=True,use_container_width=True)
    mnq=next(r for r in rows if r['instrument']=='MNQ' and r['model']=='candle')
    b=mnq['distance_bins'];total=sum(b.values())
    if total:
        cumulative=0;data=[]
        for k,label in [('le1','1 tick'),('le2','2 ticks'),('le4','4 ticks'),('le8','8 ticks')]:
            cumulative+=b[k];data.append({'Tolerance':label,'Agreement':cumulative/total,'Matches':cumulative,'Total':total})
        st.caption('MNQ candle distance sensitivity — unchanged qualification threshold: two ticks.')
        st.dataframe(pd.DataFrame(data),hide_index=True,use_container_width=True)
    else:st.caption('No paired MNQ candle-distance observations yet.')
    st.caption('Wilson intervals are descriptive; temporal dependence and missing evidence can reduce effective sample size.')
