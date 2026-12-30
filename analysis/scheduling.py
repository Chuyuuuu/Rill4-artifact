"""Paired sensitivity check for the isolated guest's host scheduling delays."""
import numpy as np
import datetime as dt
from records import DATA,line_records,write_csv
from estimation import block_matrix,contrast,ratio_effect,draw,interval
from outcomes import rate,ORDER
from timing import DELAY

def check(name,rows):
    clock=line_records(DATA/'clock'/(name+'.jsonl.gz'))
    assert len(clock)==len(rows)
    prev=None
    for ordinal,(r,s) in enumerate(zip(rows,clock),1):
        assert s['ordinal']==ordinal
        assert r['profile']==s['profile'] and r['arm']==s['arm']
        assert s['poll_period_us']==10000
        assert 0<=s['ge50ms']<=s['ge10ms']<=s['polls']
        assert (s['max_excess_us']>=50000)==(s['ge50ms']>0)
        assert (s['max_excess_us']>=10000)==(s['ge10ms']>0)
        a,b,c=[dt.datetime.fromisoformat(x)for x in (s['start_utc'],r['start_utc'],s['end_utc'])]
        # The observer consumes a pipe asynchronously. The next setup can
        # start before the observer reads the preceding completion line.
        assert a<c and b<c
        if ordinal==1:assert a-dt.timedelta(milliseconds=1)<=b
        if prev:assert prev==a
        prev=c
    return clock

def evaluate(frames):
    diagnostics=[]
    contrasts=[]
    for series,rows in frames.items():
        if not (DATA/'clock'/(series+'.jsonl.gz')).exists():continue
        clock=check(series,rows)
        lates=np.asarray([max(0,(dt.datetime.fromisoformat(c['start_utc'])-
                   dt.datetime.fromisoformat(r['start_utc'])).total_seconds()*1000)
                   for r,c in zip(rows,clock)])
        lags=np.array([s['max_excess_us']/1e3 for s in clock])
        flagged={(r['block'],r['profile'])for r,c in zip(rows,clock)if c['ge50ms']}
        all_blocks={(r['block'],r['profile'])for r in rows}
        diagnostics.append(dict(series=series,n=len(rows),cells=len(all_blocks),flagged_cells=len(flagged),
              isolated_flags=int((lags>=50).sum()),observer_start_late_over_1ms=int((lates>1).sum()),
              observer_start_late_over_50ms=int((lates>50).sum()),max_start_late_ms=lates.max(),
              p50_ms=np.percentile(lags,50),
              p90_ms=np.percentile(lags,90),p99_ms=np.percentile(lags,99),max_ms=lags.max()))
        tests=[]
        if series in ('feedback','concurrent','deep'):
            tests=[('full','path'),('full','ignore'),('ignore','path'),('full','cum')]
        if series=='timingrep':tests=[('timer','path'),('full','timer'),('full','path')]
        assert tests
        keys=list(DELAY) if series=='timingrep'else [p for p in ORDER if any(r['profile']==p for r in rows)]
        block_ids=sorted(set(r['block']for r in rows))
        for x,y in tests:
            active=keys
            mask=np.array([[(b,p) in flagged for p in active]for b in block_ids])
            delta=block_matrix(rows,active,rate,x,y)
            delta[mask]=np.nan
            base=dict(series=series,numerator=x,denominator=y)
            for i,key in enumerate(active):
                valid=delta[:,i][np.isfinite(delta[:,i])]
                if len(valid)<2:continue
                contrasts.append(dict(**base,profile=key,paired=len(valid),**contrast(valid)))
            if np.isfinite(delta).any(axis=0).all():
                center=np.nanmean(delta,axis=0).mean()
                # Preserve pairing throughout each sampled round. Exclude a draw
                # only when a whole condition is unobserved in that draw.
                z=delta[draw(len(delta))]
                z=z[np.isfinite(z).any(axis=1).all(axis=1)]
                lo,hi=interval(100*np.expm1(np.nanmean(z,axis=1).mean(axis=1)))
                contrasts.append(dict(**base,profile='all',paired=int(np.isfinite(delta).sum()),
                    n=len(delta),effect=ratio_effect(center),low=lo,high=hi,retained_draws=len(z)))
    if diagnostics:write_csv('scheduler-lag.csv',diagnostics)
    if contrasts:write_csv('scheduler-effects.csv',contrasts)
    return contrasts
