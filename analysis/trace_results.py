"""Paired timing-by-controller analysis. The randomization unit for intervals is a round."""
from collections import defaultdict
import math
import numpy as np
import records as rec
from trace_records import PLAN,audit,abscissa,MS,RATES
from estimation import contrast

ID=('host','block','profile','arm','condition')
SCALE=('normal','omit','reference')
START,STOP=PLAN['window_ms']
STEP=20
EDGES=np.arange(0,701,STEP)
GROUPS=[(host,pr) for host in ['remote','guest'] for pr in PLAN['profiles']]

def median(a):
    a=[i for i in a if i is not None]
    return float(np.median(a)) if a else None

def distribution(values):
    x=[v for v in values if v is not None]
    return [float(j) for j in np.quantile(x,[.25,.5,.75])] if x else [None]*3

def qmean(q,a,b,fields):
    # Linear interpolation at both boundaries, time-weighted integration in between.
    t=abscissa(q)
    inner=t[(t>a)&(t<b)]
    times=np.r_[a,inner,b]
    values=np.interp(times,t,q[:,fields].mean(axis=1))
    return float(np.sum(np.diff(times)*(values[1:]+values[:-1])*.5)/(b-a))

def series(q,events,acks):
    # Assignment uses the UDP write return time. Counts are inclusive of each right boundary.
    times=np.array([a['tx_ns'] for a in acks])/MS
    submitted=np.array([(e[10]/MS,e[7])for e in events if e[0]==1])
    accepted=submitted[(submitted[:,0]>=0)]
    out=np.zeros((len(EDGES)-1,5))
    for group in (1,2):
        v=[e for e in events if e[0]==5 and e[2]==group]
        ticks=np.array([e[31]/MS for e in v])
        assert np.all(np.diff(ticks)>=0)
        targets=np.array([v[0][5]]+[e[6]for e in v])*RATES
        out[:,1]+=targets[np.searchsorted(ticks,EDGES[1:],side='right')]
    out[:,0]=np.searchsorted(np.sort(times),EDGES[1:],side='right')
    out[:,2]=np.diff([np.sum(accepted[accepted[:,0]<=x,1]) for x in EDGES])*8/(STEP*1000)
    out[:,3]=[qmean(q,l,r,[5,10])for l,r in zip(EDGES,EDGES[1:])]
    out[:,4]=[qmean(q,l,r,[15,20])for l,r in zip(EDGES,EDGES[1:])]
    return out

def measure(r,obs):
    key={k:r[k] for k in ID}
    x={**key,'order':r['order'],'ok':r['ok'],'max_excess_us':r['max_excess_us']}
    if not r['ok']:return dict(x,reason=r['reason']),[],[],None
    x.update(goodput_mbps=8*r['bytes']/r['elapsed_us'],elapsed_ms=r['elapsed_us']/1000,
             first_ms=r['first_us']/1000,setup_ms=r['setup_ms'],session_checks_settled=r['c']['session_due'],
             drops=sum(r['net'][f'fwd{d}']['drops'] for d in (0,1)),
             forward_packets=sum(r['net'][f'fwd{d}']['attempts'] for d in (0,1)),
             cpu_ms=(r['s']['cpu_us']+r['c']['cpu_us'])/1000)
    if obs is None:return x,[],[],None
    q,t,acks,exits=map(obs.get,['q','trace','acks','exits'])
    srv=t['s']['events']
    end=r['elapsed_us']*1000
    assert end>EDGES[-1]*MS
    standalone=[a['family'] for a in acks if a['standalone']]
    session=[a for a in acks if a['trigger']==2]
    early=[a for a in session if (a['slack_ns'] or 0)>0]
    due=[a for a in obs['due'].values() if 0<=a[1]<=end and a[2]==2]
    assert len(early)<=len(session)<=len(due)
    if r['arm']=='path':assert not due
    scheduled=[z for z in exits if z['scaled']]
    assert len(scheduled)<=2
    at={a['rx_ns']:a for a in acks}
    for v in exits:
        e=at.get(v.get('transition_rx_ns'))
        v.update(matched_ack=int(bool(e)),session_ack_trigger=int(bool(e) and e['trigger']==2))
    values=series(q,srv,acks)
    tx=np.array([(e[10]/MS,e[7]) for e in srv if e[0]==1])
    tx=tx[(tx[:,0]>START)&(tx[:,0]<=STOP)]
    submit=float(tx[:,1].sum()*8/((STOP-START)*1000))
    assert np.isclose(submit,values[(EDGES[1:]>START)&(EDGES[1:]<=STOP),2].mean())
    lo,hi=PLAN['startup_ms']
    earlyq=q[(abscissa(q)>=lo)&(abscissa(q)<=hi)]
    samples=np.diff(abscissa(q))
    x.update(standalone=len(standalone),standalone_A=standalone.count(0),
        return_switches=sum(a!=b for a,b in zip(standalone,standalone[1:])),
        ack_records=len(acks),lane_reports=sum(a['reports']for a in acks),
        session_checks=len(due),session_records=len(session),
        session_standalone=sum(a['standalone']for a in session),
        closure_records=sum(a['gap']==1 for a in session),open_records=sum(a['gap']==2 for a in session),
        session_lead_records=len(early),lead_reports=sum(a['reports']for a in early),
        lead_ms=median(a['slack_ns']/MS for a in early),oldest_ms=median(a['age_ns']/MS for a in acks),
        first_ack_ms=min(a['tx_ns'] for a in acks)/MS,first_rx_ms=min(a['rx_ns'] for a in acks)/MS,
        first_session_ms=min((a['tx_ns']/MS for a in session),default=None),
        ack_by_200ms=sum(a['tx_ns']<=200*MS for a in acks),
        session_by_200ms=sum(a['tx_ns']<=200*MS for a in session),
        span_us=median((a['tx_ns']-a['tx_lo_ns'])/1e3 for a in acks),
        return_ms=median((a['rx_ns']-a['tx_ns'])/MS for a in acks),
        exit_factors=len(scheduled),loss_exits=sum(e['early']for e in exits),
        factor_gap_ms=abs(scheduled[0]['time_ms']-scheduled[1]['time_ms']) if len(scheduled)==2 else None,
        peak_resident_A=int(max(earlyq[:,5])),peak_resident_B=int(max(earlyq[:,10])),
        startup_drops=int(sum(earlyq[-1,i]-earlyq[0,i]for i in (4,9))),
        window_sent_mbps=submit,window_qlen=qmean(q,START,STOP,[5,10]),
        window_target_mbps=float(values[(EDGES[1:]>START)&(EDGES[1:]<=STOP),1].mean()),
        max_sample_gap_ms=float(max(samples)),sample_spacing_ms=median(samples),
        q_samples=len(q),dump_us=median((q[:,1]-q[:,0])/1e3),
        max_packet_boundary_diff=obs['discrepancy'],
        drift_abs_ns=max(abs(t[y]['drift_ns'])for y in ['s','c']),
        control_unsent=int(r['c']['unsent']+r['s']['unsent']))
    return x,[dict(key,**e)for e in exits],[dict(key,**a) for a in acks],values

def comparisons(rows):
    result=[]
    for host,pr in GROUPS:
        cells=defaultdict(dict)
        for r in rows:
            if (r['host'],r['profile'])==(host,pr) and r['ok']:
                cells[r['condition'],r['arm']][r['block']]=r
        def metric(cond,arm,field,blocks):
            return np.array([cells[cond,arm][b][field]for b in blocks])
        def lograt(cond,blocks):
            return np.log(metric(cond,'timer','goodput_mbps',blocks)/metric(cond,'path','goodput_mbps',blocks))
        def times(cond,blocks):
            return metric(cond,'path','elapsed_ms',blocks)-metric(cond,'timer','elapsed_ms',blocks)
        def add(k,values,unit='percent',joint=False):
            kw={'simultaneous':4 if joint else 1}
            if unit!='percent':kw['scale']=float
            result.append(dict(host=host,profile=pr,contrast=k,unit=unit,**contrast(values,**kw)))
        full=sorted(set.intersection(*(set(cells[cond,arm])for cond in SCALE[:2]for arm in PLAN['arms'])))
        refs=sorted(set(full).intersection(*(set(cells['reference',arm])for arm in PLAN['arms'])))
        for cond in SCALE:
            ids=refs if cond=='reference' else full
            add('Timer_Path_'+cond,lograt(cond,ids))
            add('Path_minus_Timer_'+cond,times(cond,ids),'ms')
        add('interaction',lograt('normal',full)-lograt('omit',full),joint=True)
        # Sensitivity only. Retain every observed trial for the planned estimates.
        unflagged=[b for b in full if all(cells[c,a][b]['max_excess_us']<50_000
                                for c in SCALE[:2] for a in PLAN['arms'])]
        if len(unflagged)>1:
            add('interaction_unflagged',lograt('normal',unflagged)-lograt('omit',unflagged))
        add('time_interaction',times('normal',full)-times('omit',full),'ms')
        add('observer_interaction',lograt('normal',refs)-lograt('reference',refs))
        for arm in PLAN['arms']:
            def gp(c,b):return metric(c,arm,'goodput_mbps',b)
            add(arm+'_omit_normal',np.log(gp('omit',full)/gp('normal',full)))
            add(arm+'_normal_reference',np.log(gp('normal',refs)/gp('reference',refs)))
        for k,unit in [('window_sent_mbps','Mbit/s'),('window_qlen','frames'),('oldest_ms','ms'),
                       ('first_ack_ms','ms'),('ack_by_200ms','records'),('session_lead_records','records')]:
            add(k,metric('normal','timer',k,full)-metric('normal','path',k,full),unit)
    # Post hoc diagnostic for the trough itself. Hold ACK policy fixed within a round.
    for host in dict.fromkeys(h for h,_ in GROUPS):
        for arm in PLAN['arms']:
            index={(x['block'],x['profile'],x['condition']):x['goodput_mbps'] for x in rows
                   if x['host']==host and x['arm']==arm and x['ok']}
            blocks=[b for b in range(1,PLAN['blocks']+1)if all(
                (b,p,cond) in index for cond in SCALE[:2] for p in PLAN['profiles'])]
            def movement(cond):
                return np.array([math.log(index[b,'b60',cond]/index[b,'even',cond]) for b in blocks])
            normal,omit=map(movement,SCALE[:2])
            for mode,values in [('normal',normal),('omit',omit),('contrast',normal-omit)]:
                result.append(dict(host=host,profile='b60_over_even',contrast=arm+'_'+mode,
                                   unit='percent',**contrast(values)))
    return result

def summarize(rows,exits):
    out=[]
    keys=['host','profile','condition','arm']
    branches=rec.groups(exits,keys)
    for group,items in sorted(rec.groups(rows,keys).items()):
        ref=group[2]=='reference'
        row=dict(zip(keys,group))
        v=[a for a in items if a['ok']]
        row.update(n=len(v),failed=len(items)-len(v))
        for k in v[0]:
            if k in ID or k in ('ok','order'):continue
            q1,q2,q3=distribution([e[k]for e in v])
            row[k]=q2
            if k in ['lead_ms','window_sent_mbps','oldest_ms','factor_gap_ms','session_lead_records']:
                row[k+'_p25']=q1
                row[k+'_p75']=q3
        if not ref:
            for n in [0,1,2]:
                w=[x for x in v if x['exit_factors']==n]
                row['factors_'+str(n)]=len(w)
                row['mbps_factors_'+str(n)]=median(x['goodput_mbps']for x in w)
            for k in ['session_records','session_checks','lead_reports','session_lead_records','ack_records','lane_reports','standalone','standalone_A','return_switches']:
                row[k+'_total']=sum(x[k] for x in v)
            for kind in ('scaled','early'):
                z=[b for b in branches[group]if b[kind]]
                row[kind+'_groups']=len(z)
                row[kind+'_gate_below']=sum(b['gate_below'] for b in z)
                row[kind+'_ack_matched']=sum(b['matched_ack'] for b in z)
                for k in ['time_ms','rate_mbps','before_mbps','pre_factor_mbps','prior_queue_ms','queue_ms','base_ms','loss_gate_max_pp']:
                    row[kind+'_'+k]=median(e[k] for e in z)
        out.append(row)
    return out

def reduce_all(save=True):
    import trace_view
    rows,exits,acks=[],[],[]
    display={}
    curves=defaultdict(list)
    for name in PLAN['series']:
        before=len(rows)
        for r,o in audit(name):
            x,b,a,m=measure(r,o)
            rows.append(x)
            exits.extend(b)
            acks.extend(a)
            if m is not None:
                curve=tuple(x[k] for k in ('host','profile','condition','arm'))
                curves[curve].append(m)
                if save:display['-'.join((*curve,str(x['block'])))]=trace_view.pack(r,o,a,b)
        print(name,len(rows)-before,'attempts,',sum(not v['ok']for v in rows[before:]),'incomplete',flush=True)
    effects=comparisons(rows)
    summary=summarize(rows,exits)
    if not save:return
    trace_view.write(display)
    timebins=[]
    for key,m in sorted(curves.items()):
        for n,bin_end in enumerate(EDGES[1:]):
            d=dict(zip(['host','profile','condition','arm'],key))
            d.update(end_ms=bin_end,n=len(m))
            for j,k in enumerate(['cumulative_ack','target_mbps','sent_mbps','fwd_frames','rev_frames']):
                d[k+'_p25'],d[k],d[k+'_p75']=distribution(np.array(m)[:,n,j])
            timebins.append(d)
    for fn,records in [('trials',rows),('summary',summary),('exits',exits),('ack-writes',acks),
                       ('timeseries',timebins),('effects',effects)]:
        rec.write_csv('trace-'+fn+'.csv',records)
    return rows,summary,effects,timebins

if __name__=='__main__':reduce_all()
