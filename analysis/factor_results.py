"""Offline event reduction. Sender and receiver clocks are never differenced across sites."""
from collections import defaultdict,Counter
import numpy as np
import records as rec
import factor_records as fr
import factor_effects as fx
from trace_results import qmean
from trace_records import MS,transitions
from statistics import median

CELL=['host','profile','arm','policy','limit_b']
NAMES=['ack_count','pacing_mbps','cap_kib','flight_kib','submitted_mbps','fwd_frames','rev_frames']
DT=20

def med(items):
    v=[x for x in items if x is not None and np.isfinite(x)]
    return float(median(v)) if v else None

def signal(series,ticks):
    # Hold the last *observed* value until the next tick. Never invent initial
    # flight or rate assignments before the first observation for each family.
    series.sort()
    times=np.array([x[0]for x in series])
    y=np.array([x[1:]for x in series])
    at=np.searchsorted(times,ticks,side='right')-1
    return np.where(at[:,None]>=0,y[at],np.nan)

def sample_cc(caps,ticks):
    groups=defaultdict(list)
    for v in caps:groups[(v[1],v[2])].append(v)
    families=[[],[]]
    for group in groups.values():
        v=group[0]
        assert all(z[4]==v[4]for z in group)
        families[v[4]].append((max(z[14] for z in group)/MS,
            sum(z[7]for z in group)*8e-6,sum(z[5]for z in group)/1024,sum(z[6]for z in group)/1024))
    assert all(families)
    return signal(families[0],ticks)+signal(families[1],ticks)

def bins(obs,end,field):
    # Cross-site: two distinct abscissas. On the sender, zero is the first
    # large write. On the receiver and bridge it is the application timer.
    max_time=min(end//MS,2000 if field else 700)
    ticks=np.arange(DT,max_time+1,DT,dtype=float)
    edges=np.r_[0,ticks]
    scores=sample_cc(obs['caps'],ticks)
    times=np.array([x['tx_ns']/MS for x in obs['links'] if 0<=x['tx_ns']<end])
    n=np.searchsorted(np.sort(times),ticks,side='right')
    writes=np.array([(v[10]/MS,v[7]) for v in obs['trace']['s']['events'] if v[0]==1 and v[10]>=0])
    pos=np.searchsorted(edges,writes[:,0],side='left')
    vol=np.bincount(pos,weights=writes[:,1],minlength=len(edges))[1:len(edges)]*8/(DT*1000)
    # Integrals of the piecewise-linear interpolation of actual sample times.
    q=obs['q']
    qt=fr.old.abscissa(q)
    together=np.unique(np.r_[edges,qt[(qt>0)&(qt<=ticks[-1])]])
    queue=[]
    for f in [[5,10],[15,20]]:
        y=np.interp(together,qt,q[:,f].mean(axis=1))
        cum=np.r_[0,np.cumsum(np.diff(together)*(y[:-1]+y[1:])*.5)]
        queue.append(np.diff(cum[np.searchsorted(together,edges)])/DT)
    return ticks,np.column_stack([n,scores,vol,*queue])

def exit_records(obs,end,field):
    # WAN 两端的日志使用独立时钟。只对发送端自己的记录判断启动退出。
    ticks=[v for v in obs['trace']['s']['events'] if v[0]==5 and v[1]>=0]
    if field:end=max(v[1]for v in ticks)+1
    exits=transitions(obs['trace'],end,False)
    family={v[2]:v[4] for v in obs['caps']}
    assert len(family)==2 and set(family.values())=={0,1}
    assert all(family[v[2]]==v[4] for v in obs['caps'])
    for e in exits:
        kept=[v for v in ticks if v[2]==e['group'] and v[1]<end]
        assert kept
        e.update(family=family[e['group']],samples=len(kept),start_state=kept[0][3],
                 end_state=kept[-1][4],startup_only=int(all(v[3]==v[4]==0 for v in kept)),
                 last_tick_ms=kept[-1][1]/MS)
        if e['startup_only']:assert e['branch']==-1
    return sorted(exits,key=lambda e:e['family'])

def measure(r,obs,exits=None):
    x={k:r[k]for k in fr.ID}
    x['ok']=r['ok']
    field=r['host']=='cross'
    if field:
        x.update(part=r['part'],trial_id=r['id'],setup_ms=r.get('setup_ms'),
                 active4=r.get('active4'),active6=r.get('active6'),fast=r.get('fast'))
    if not r['ok']:
        x.update(stage=r['stage'],reason=r.get('reason',r.get('issues',r.get('controller_error'))))
        return x,None
    end=r['elapsed_us']*1000
    links=[v for v in obs['links'] if 0<=v['tx_ns']<end]
    own=[v for v in links if v['standalone']]
    sessions=[v for v in own if v['trigger']==2]
    early=[v for v in sessions if (v['slack_ns'] or 0)>0 and v['reports']]
    net=r['net']
    c,s=r['c'],r['s']
    merged=r['host']=='client' and r['condition']=='merged'
    if merged:x['policy']='merged'
    # Before redirection the B action and A egress both see these frames.
    # Count each exactly once at the final queue.
    def n(side,k):
        if merged and side=='rev':return net['rev0'][k]
        return sum(net[side+str(i)][k]for i in (0,1))
    families=[v['family']for v in own]
    assert families
    ticks,curve=bins(obs,end,field)
    mid=curve[(ticks>400)&(ticks<=600)]
    q=obs['q']
    x.update(goodput_mbps=r['bytes']*8/r['elapsed_us'],first_ms=r['first_us']/1000,elapsed_ms=r['elapsed_us']/1000,
        return_bytes=n('rev','offered'),return_attempts=n('rev','attempts'),return_drops=n('rev','drops'),
        return_A=net['rev0']['attempts'],forward_attempts=n('fwd','attempts'),
        forward_drops=n('fwd','drops'),b_drops=net['fwd1']['drops'],a_drops=net['fwd0']['drops'],
        return_drop_pct=100*n('rev','drops')/n('rev','attempts'),
        reports=c['formed_paths'],report_bytes=c['formed_path_bytes'],sym_bytes=c['formed_sym_bytes'],
        candidate=s['retired']-s['same'],same=s['same'],retired=s['retired'],source=s['sources'],
        candidate_per_k=1000*(s['retired']-s['same'])/s['sources'],retry_per_k=1000*s['retry']/s['sources'],
        standalone=len(own),standalone_A=families.count(0),standalone_A_pct=100*families.count(0)/len(own),
        switches=sum(a!=b for a,b in zip(families,families[1:])),session_tx=len(sessions),
        early=len(early),early_slack_ms=med(v['slack_ns']/MS for v in early),
        ack_writes=len(links),ack_peer=sum(v['peer_ns']is not None for v in links),
        ack_all=len(obs['links']),peer_all=sum(v['peer_ns']is not None for v in obs['links']),
        latency_ms=med(v['age_ns']/MS for v in links if v['age_ns']is not None),
        lane_samples=len(obs['caps']),queue_samples=len(q),delta_packets=obs['delta'],
        unsent_reports=obs['unsent_reports'],unlinked_peer=obs['unlinked_peer'],other_standalone=obs['other_standalone'],
        cc_drift_ns=max(abs(obs['trace'][side]['drift_ns']) for side in 'cs'),
        max_observer_us=r.get('max_excess_us'),host_cpu_ms=(s['cpu_us']+c['cpu_us'])/1000,
        cap_kib=med(mid[:,2]),flight_kib=med(mid[:,3]),pacing_mbps=med(mid[:,1]),
        submitted_mbps=float(mid[:,4].mean()),fwd_frames=qmean(q,400,600,[5,10]),
        qstep_ms=med(np.diff(q[:,0])/MS))
    x.update({k:v for k,v in c.items() if k.startswith('gate_')})
    x.update(rev_B_input=net['rev1']['attempts'],rev_B_sent=net['rev1']['packets'],
             rev_A_sent=net['rev0']['packets'],piggy_B=sum(not v['standalone'] and v['family']==1 for v in links))
    for i,k in enumerate(['A','B']):
        x[k+'_min_rtt_ms']=min((v[9]/MS for v in obs['caps'] if v[4]==i and v[9]>0),default=None)
    ex=exit_records(obs,end,field)
    if exits is not None:exits.extend({**{k:x[k]for k in fr.ID},**e} for e in ex)
    x.update(both_scaled=int(all(v['scaled']for v in ex)),scaled=sum(v['scaled']for v in ex),
             both_early=int(all(v['early']for v in ex)),early_exit=sum(v['early']for v in ex),
             startup_only=int(all(v['startup_only']for v in ex)),exited=sum(v['branch']>=0 for v in ex))
    for i,e in enumerate(ex):
        x.update({('A_' if i==0 else 'B_')+k:e.get(k) for k in ('branch','time_ms','rate_mbps','queue_ms')})
    if field:
        x.update(adapter_wall_ms=r['adapter_time_ns'][0]/MS,adapter_cpu_ms=r['adapter_time_ns'][1]/MS,
                 before_shape_ms=r['setup_to_shape_ms'])
        for i,k in enumerate(['A','B']):
            x.update({k+'_link_'+n:v for n,v in r['adapter'][i].items()})
            srtt=[v[8]/MS for v in obs['caps'] if v[4]==i and v[8]>0]
            x[k+'_srtt_ms']=med(srtt)
    return x,(ticks,curve)

def summarize(rows,all_bins):
    summary=[]
    curves=[]
    for key,group in rec.groups(rows,CELL).items():
        g=[x for x in group if x['ok']]
        h=dict(zip(CELL,key))
        out=dict(**h,n=len(g),failed=len(group)-len(g))
        summary.append(out)
        if not g:continue
        for k in g[0]:
            if k not in fr.ID and k not in ('ok','part','trial_id'):out[k]=med(x[k] for x in g)
        for k in ['both_scaled','both_early','startup_only','exited','early_exit','scaled','standalone','standalone_A','ack_writes','ack_peer',
                  'ack_all','peer_all','candidate','source','return_attempts','return_drops','gate_pick','gate_pin','gate_none',
                  'gate_skip','gate_pass','gate_loss','gate_age','gate_hold','gate_block','lane_samples','queue_samples',
                  'rev_B_input','rev_B_sent','rev_A_sent','piggy_B']:
            if k in g[0]:out[k+'_total']=sum(x[k]for x in g)
        out['pooled_drop_pct']=100*out['return_drops_total']/out['return_attempts_total']
        out['pooled_candidate_per_k']=1000*out['candidate_total']/out['source_total']
        out['pooled_A_pct']=100*out['standalone_A_total']/out['standalone_total']
        obs=all_bins[key]
        assert len(obs)==len(g)
        length=max(len(ticks) for ticks,a in obs)
        stack=np.full((len(obs),length,len(NAMES)),np.nan)
        for i,(ticks,y)in enumerate(obs):stack[i,:len(y)]=y
        for j in range(length):
            z=dict(**h,end_ms=(j+1)*DT,trials=len(obs))
            for col,n in enumerate(NAMES):
                w=stack[:,j,col]
                w=w[np.isfinite(w)]
                z[n+'_n']=len(w)
                z[n+'_p25'],z[n],z[n+'_p75']=np.quantile(w,[.25,.5,.75]) if len(w) else [None]*3
            curves.append(z)
    return summary,curves

def field_windows(rows,save):
    # 同一窗口的回显共享线路条件，只作链路描述，不作额外的独立样本。
    outer=rec.groups([x for x in rows if x['host']=='cross'],['part'])
    if not outer:return
    windows=rec.line_records(fr.DIR/'routewan.windows.jsonl.gz')
    assert [k[0] for k in outer]==[w['part']for w in windows]
    summary=[]
    for w in windows:
        trials=outer[(w['part'],)]
        ok=[x for x in trials if x['ok']]
        assert w['start']<w['end'] and len(w['probe'])==2
        a=dict(part=w['part'],start=w['start'],end=w['end'],attempts=len(trials),verified=len(ok))
        for ip,p in zip(('4','6'),w['probe']):
            replies=[t for t in p if t is not None]
            assert len(p)==12 and replies and min(replies)>0
            a.update({'v'+ip+'_'+k:v for k,v in dict(sent=len(p),matched=len(replies),
                      min_ms=min(replies),median_ms=med(replies),max_ms=max(replies)).items()})
            for direction in ['in','out']:
                key='p61910'+ip+'_'+direction+'_bytes'
                assert 0<=w['pre'][key]<=w['before'][key]<=w['post'][key]
                a['v'+ip+'_'+direction+'_bytes']=w['post'][key]-w['before'][key]
        a.update(adapter_cpu_pct=med(100*x['adapter_cpu_ms']/x['adapter_wall_ms']for x in ok),
                 shape_wait_ms=med(x['before_shape_ms']for x in ok),
                 startup_only=sum(x['startup_only']for x in ok),both_scaled=sum(x['both_scaled']for x in ok),
                 ack_all=sum(x['ack_all']for x in ok),ack_matched=sum(x['peer_all']for x in ok))
        summary.append(a)
    if save:rec.write_csv('site-windows.csv',summary)

def reduce_all(names=None,save=True,plot_runs=None):
    rows=[]
    exits=[]
    all_bins=defaultdict(list)
    for name in names or fr.SPEC['series']:
        for r,obs in fr.audit(name):
            x,series=measure(r,obs,exits)
            if series is not None:
                cell=tuple(x[k]for k in CELL)
                all_bins[cell].append(series)
                if plot_runs is not None:
                    assert (cell,x['block']) not in plot_runs
                    plot_runs[cell,x['block']]=series
            rows.append(x)
        print('verified',name,len([r for r in rows if r['host']==fr.SPEC['series'][name]['host']]),flush=True)
    field_windows(rows,save)
    import factor_sensitivity
    factor_sensitivity.evaluate(names,save)
    summary,curves=summarize(rows,all_bins)
    effects=fx.paired(rows)
    assert len(exits)==2*sum(r['ok'] for r in rows)
    if save:
        rec.write_csv('controls-exits.csv',exits)
        for f,v in [('trials',rows),('cells',summary),('effects',effects),('curves',curves)]:
            rec.write_csv('controls-'+f+'.csv',v)
    return rows,summary,effects,curves

if __name__=='__main__':
    import sys
    reduce_all(names=sys.argv[1:] or None)
