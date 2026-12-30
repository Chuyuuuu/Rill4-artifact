"""Decompose session feedback into a deadline, an encoded field and sender use."""
import math
import numpy as np
from estimation import contrast,table,median
from outcomes import by_arm,cost,rate,reverse,cpu,rev_pkts,retries,count_net
from records import TEX,groups,study,write_csv

DELAY={'even':40,'b60':60,'b80':80,'b120':120,'skew':160,'b240':240}
CONDITIONS={k:list(DELAY) for k in ('timing','timingrep')}
# log responses in the four factorial cells, ordered (path,timer,piggy,full)
ARMS=('path','timer','piggy','full','pad','ignore')
WEIGHTS={
    'timer/path':(-1,1,0,0),
    'full/piggy':(0,0,-1,1),
    'piggy/path':(-1,0,1,0),
    'full/timer':(0,-1,0,1),
    'full/path':(-1,0,0,1),
    'interaction':(1,-1,-1,1),
    'timer_main':(-.5,.5,-.5,.5),
    'field_main':(-.5,-.5,.5,.5),
    'pad/timer':(0,-1,0,0,1,0),
    'ignore/pad':(0,0,0,0,-1,1),
    'full/ignore':(0,0,0,1,0,-1),
    'ignore/timer':(0,-1,0,0,0,1)
}
METRICS=dict(goodput=rate,elapsed_us=lambda r:r['elapsed_us'],first_us=lambda r:r['first_us'],
             return_KiB=reverse,return_frames=rev_pkts,offered=cost,cpu=cpu,
             formed_lane_reports=lambda r:r['c']['formed_paths'])
ABSOLUTE=dict(retries_per_k=retries,session_due=lambda r:r['c']['session_due'],
              path_due=lambda r:r['c']['lane_due'],path_bytes=lambda r:r['c']['formed_path_bytes'],
              sym_bytes=lambda r:r['c']['formed_sym_bytes'],
              fwd_drop_pp=lambda r:100*count_net(r,'drops','fwd')/count_net(r,'attempts','fwd'),
              rev_drop_pp=lambda r:100*count_net(r,'drops','rev')/count_net(r,'attempts','rev'))

def score_grid(rows,arms,f,log):
    lookup={(r['block'],r['arm']):r for r in rows}
    blocks=sorted({r['block']for r in rows})
    def cell(r):
        x=f(r)
        if not log or np.isnan(x):return x
        assert x>0,(r['experiment'],r['profile'],r['arm'],x)
        return math.log(x)
    return np.asarray([[cell(lookup[b,arm]) for arm in arms] for b in blocks])

def deadline(r):
    return rate(r) if r['ok'] else 8*r['size']*r['streams']/(1e6*r['timeout'])

def estimate(name,rows):
    arms=ARMS
    results=[]
    for condition in CONDITIONS[name]:
        sub=[r for r in rows if r['profile']==condition]
        tested=[(k,f,True) for k,f in METRICS.items()]+[(k,f,False) for k,f in ABSOLUTE.items()]
        if not all(x['ok'] for x in sub):tested.append(('deadline_goodput',deadline,True))
        for metric,f,log in tested:
            grid=score_grid(sub,arms,lambda r: f(r) if r['ok'] or f==deadline else np.nan,log)
            for which,w in WEIGHTS.items():
                if len(w)>len(arms):continue
                vector=np.array(w)
                select=vector!=0
                scores=grid[:,:len(w)][:,select]@vector[select]
                paired=scores[np.isfinite(scores)]
                if len(paired)<2:continue
                simultaneous=2 if (name,condition,metric)==('timing','even','goodput') and which in (
                    'timer/path','full/timer') else 1
                change=contrast(paired,simultaneous=simultaneous,**({} if log else {'scale':float}))
                results.append(dict(series=name,profile=condition,comparison=which,metric=metric,
                    unit='percent'if log else 'difference',planned=len(grid),family_size=simultaneous,**change))
    return results

def summarize(rows):
    out=[]
    for (experiment,profile,arm),data in groups([r for r in rows if r['ok']],['experiment','profile','arm']).items():
        total=lambda source,key:sum(r[source][key]for r in data)
        entry=dict(series=experiment,profile=profile,arm=arm,n=len(data))
        for key in ('formed_sym_bytes','formed_path_bytes','formed_syms','formed_paths','session_due','lane_due'):
            entry[key+'_median']=median([r['c'][key]for r in data])
            entry[key+'_sum']=total('c',key)
        for key in ('sources','retired','same','other','cancel','reports','retry'):
            entry[key]=total('s',key)
        for side in ('fwd','rev'):
            entry[side+'_drop_pct']=100*sum(count_net(r,'drops',side)for r in data)/sum(count_net(r,'attempts',side)for r in data)
        n=entry['retired']
        entry['overlap_pct']=100*entry['same']/n if n else None
        entry['candidates_per_k']=1000*(n-entry['same'])/entry['sources']
        out.append(entry)
    return out

def analyze(frames):
    effects=[]
    summary=[]
    for name in CONDITIONS:
        data=frames[name]
        effects+=estimate(name,data)
        summary+=summarize(data)
    write_csv('timing-effects.csv',effects)
    write_csv('timing-diagnostics.csv',summary)
    original_tables(frames['timing'],effects,summary)
    return effects

def original_tables(data,effects,summary):
    dest=TEX/'auto'
    arm_rows=[]
    base={x['arm']:x for x in by_arm(data) if x['profile']=='even'}
    diag={x['arm']:x for x in summary if x['series']=='timing' and x['profile']=='even'}
    for arm in ARMS:
        cell=base[arm]
        z=diag[arm]
        arm_rows.append([arm.title(),f"{cell['median_mbps']:.1f}",f"{z['session_due_median']:.1f}",
            f"{z['formed_paths_median']:.1f}",f"{z['formed_sym_bytes_median']/1024:.2f}",
            f"{cell['median_return_KiB_MiB']:.1f}",f"{cell['median_retries_per_k']:.1f}"])
    (dest/'timing-arms.tex').write_text(table(arm_rows,(4,)))

if __name__=='__main__':
    analyze({k:study(k)for k in CONDITIONS})
