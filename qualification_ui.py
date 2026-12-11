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

def decode_report(wire):
    if not isinstance(wire,dict) or wire.get('version')!=2 or wire.get('execution_authorized') is not False:
        return wire
    keys=wire['keys'];rows=[]
    if not isinstance(keys,list) or len(keys)>32 or len(set(keys))!=len(keys):raise ValueError('keys')
    if len(wire['rows'])!=6:raise ValueError('rows')
    for s,m,passed,total,gates,bins,receipt in wire['rows']:
        checks={}
        for index,v in gates.items():
            i=int(index)
            if not 0<=i<len(keys) or v[0] not in (0,1):raise ValueError('gate')
            if len(v)==3:
                checks[keys[i]]=dict(passed=bool(v[0]),observed=v[1],minimum=v[2])
            elif len(v)==6:
                if not 0<=v[1]<=v[2]:raise ValueError('counts')
                checks[keys[i]]=dict(passed=bool(v[0]),success=v[1],total=v[2],rate=v[1]/v[2] if v[2] else None,
                    minimum=v[3],minimum_n=v[4],wilson95_lower=v[5])
            else:raise ValueError('gate length')
        if total!=len(checks) or passed!=sum(x['passed'] for x in checks.values()) or len(bins)!=5:raise ValueError('coverage')
        rows.append(dict(instrument=s,model=m,passed=passed,total=total,checks=checks,
            statistical_pass=bool(total and passed==total),execution_authorized=False,
            distance_bins=dict(zip(('le1','le2','le4','le8','gt8'),bins)),receipt_only_quotes=receipt))
    def evidence(name,size):
        x=wire.get(name,{})
        if not isinstance(x,dict) or set(x)-{'MES','MNQ'}:raise ValueError('evidence')
        for vals in x.values():
            if not isinstance(vals,list) or len(vals)!=size or any(type(v) is not int or v<0 for v in vals):raise ValueError('evidence count')
        return x
    return dict(version=1,as_of_ms=wire['as_of_ms'],checkpoint_count=wire['checkpoint_count'],execution_authorized=False,rows=rows,
        diagnostics=evidence('diagnostics',10),quote_evidence=evidence('quote_evidence',7),holiday_review=wire.get('holiday_review',None))

def render_qualification(url,key):
    st.subheader('MES / MNQ — Research qualification leaderboard')
    st.caption('Statistical evidence only. No broker orders, no demo activation, no automatic promotion.')
    try: report=decode_report(load_qualification(url,key))
    except (ValueError,requests.RequestException,TypeError,KeyError,IndexError):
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
    d=report.get('diagnostics',{}).get('MNQ')
    st.subheader('MNQ candle timing and price-direction diagnostics')
    if d is not None and d[0]+d[1]:
        st.caption('New instrumentation only. Earlier checkpoints did not record these details.')
        labels=['Early first trade (≤250 ms)','Late first trade','Early disagreements','Late disagreements','Trade above candle','Trade below candle','Equal prices','Trade received before/equal to candle','Trade received after candle','After candle invalidation']
        st.dataframe(pd.DataFrame({'Observation':labels,'Count':d}),hide_index=True,use_container_width=True)
    else:st.caption('Awaiting instrumented MNQ comparisons.')
    st.subheader('Quote timestamp provenance')
    e=report.get('quote_evidence',{})
    if e:
        labels=['Receipt-only agreement','Receipt-only disagreement','Stream timestamp only agreement','Stream timestamp only disagreement','Both timestamp agreement','Both timestamp disagreement','Legacy unsplit comparisons']
        st.dataframe(pd.DataFrame([dict(Instrument=s,**dict(zip(labels,vals))) for s,vals in e.items()]),hide_index=True,use_container_width=True)
        st.caption('REST updated-at is not a verified bid/ask exchange timestamp. Only both-sided timestamp evidence counts toward the strict quote gate; historical receipt-only comparisons do not qualify.')
    else:st.caption('Legacy report: quote timestamp provenance is not separated.')
    if report.get('holiday_review') is True:st.warning('Holiday schedule review required: affected checkpoints are retained but excluded from qualification.')
    st.caption('Wilson intervals are descriptive; temporal dependence and missing evidence can reduce effective sample size.')
