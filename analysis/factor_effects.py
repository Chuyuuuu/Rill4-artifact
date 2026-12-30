"""Differences of paired mean log goodput; resample rounds, never packets."""
from collections import defaultdict
import math
import numpy as np
import factor_records as fr

LOSS=[('timer/path',{'timer':1,'path':-1}),('pad/timer',{'pad':1,'timer':-1}),
      ('ignore/pad',{'ignore':1,'pad':-1}),('full/ignore',{'full':1,'ignore':-1}),
      ('ignore/path',{'ignore':1,'path':-1}),('full/path',{'full':1,'path':-1}),
      ('piggy/path',{'piggy':1,'path':-1}),('full/piggy',{'full':1,'piggy':-1}),
      ('interaction',{'full':1,'path':1,'timer':-1,'piggy':-1})]

def key(r):
    return r['profile'],r['arm'],r['policy'],r['limit_b']

def diff(a,b):
    return {a:1,b:-1}

def minus(x,y):
    return {k:x.get(k,0)-y.get(k,0) for k in sorted(set(x)|set(y)) if x.get(k,0)!=y.get(k,0)}

def families():
    yield 'loss',[(k,{('ack20',a,'auto',280):v for a,v in x.items()}) for k,x in LOSS]
    route=[]
    for arm in ('path','timer'):
        def a(t,q=160,p='auto'):return ('even' if t==40 else 'b60',arm,p,q)
        def pair(name,x):route.append((arm+'_'+name,x))
        pair('observed',diff(a(60,180),a(40)))
        for q in [160,180]:
            rtt=diff(a(60,q),a(40,q))
            fixed=diff(a(60,q,'pin'),a(40,q,'pin'))
            pair('rtt_auto_'+str(q),rtt)
            pair('rtt_pin_'+str(q),fixed)
            pair('route_x_rtt_'+str(q),minus(rtt,fixed))
            for t in (40,60):pair(f'pin_{t}_{q}',diff(a(t,q,'pin'),a(t,q)))
        for t in [40,60]:
            auto=diff(a(t,180),a(t))
            pin=diff(a(t,180,'pin'),a(t,160,'pin'))
            pair('buffer_auto_'+str(t),auto)
            pair('buffer_pin_'+str(t),pin)
            pair('route_x_buffer_'+str(t),minus(auto,pin))
    for t,pr in [(40,'even'),(60,'b60')]:
        for q in [160,180]:
            for p in ('auto','pin'):
                route.append((f'timer_path_{p}_{t}_{q}',diff((pr,'timer',p,q),(pr,'path',p,q))))
    yield 'route',route
    gates=[]
    for pr,n in fr.lab.NATIVE.items():
        for p in (fr.lab.GATES if pr in ('even','ack20') else ['joint']):
            gates.append((pr+'_'+p,diff((pr,'full',p,n),(pr,'full','auto',n))))
    yield 'scheduler',gates
    yield 'strict',[(p+'_'+a,diff((p,a,'merged',160),(p,a,'pin',160)))
                    for p in ['even','b60']for a in ['path','timer']]

def paired(rows):
    out=[]
    cfg=fr.SPEC['analysis']
    all_arms=defaultdict(lambda:defaultdict(dict))
    for row in rows:
        if not row['ok']:continue
        block=all_arms[row['host']][row['block']]
        assert key(row) not in block
        block[key(row)]=row
    for hi,h in enumerate(['guest','remote','cross','client']):
        if h not in all_arms:continue
        blocks=all_arms[h]
        for fi,(family,comparisons) in enumerate(families()):
            if h=='guest' and family!='loss':continue
            if (h=='client')!=(family=='strict'):continue
            keys=sorted(set().union(*(set(c)for name,c in comparisons)))
            keep=[i for i,b in sorted(blocks.items()) if all(k in b for k in keys)]
            n=len(keep)
            if n<2:
                print('No paired interval',h,family,n)
                continue
            baseline=np.array([[blocks[i][k]['goodput_mbps'] for k in keys] for i in keep])
            cost=np.array([[blocks[i][k]['return_bytes'] for k in keys] for i in keep])
            assert np.all(baseline>0) and np.all(cost>0)
            weights=np.array([[c.get(k,0) for k in keys]for name,c in comparisons],dtype=float)
            assert np.all(weights.sum(axis=1)==0)
            rng=np.random.default_rng(cfg['bootstrap_seed']+hi*100+fi)
            idx=rng.integers(n,size=(cfg['resample_blocks'],n))
            for metric,X in [('goodput_mbps',baseline),('return_bytes',cost)]:
                # Fixed summation order keeps the published values independent of BLAS.
                observed=np.sum(np.log(X)[:,None,:]*weights[None,:,:],axis=2)
                centre=observed.mean(axis=0)
                se=observed.std(axis=0,ddof=1)/math.sqrt(n)
                boot=np.concatenate([observed[j].mean(axis=1)for j in np.array_split(idx,40)])
                lo,hi95=np.quantile(boot,[.025,.975],axis=0)
                z=np.abs(boot-centre)/np.where(se>1e-14,se,np.inf)
                q=np.quantile(np.max(z,axis=1),.95)
                for k,(title,_) in enumerate(comparisons):
                    v=[centre[k],lo[k],hi95[k],centre[k]-q*se[k],centre[k]+q*se[k]]
                    p,l,u,fl,fu=100*np.expm1(v)
                    out.append(dict(host=h,family=family,metric=metric,contrast=title,n=n,
                        estimate=p,lo=l,hi=u,sim_lo=fl,sim_hi=fu,comparisons=len(comparisons),
                        log_mean=centre[k],log_se=se[k],max_critical=q,rounds=' '.join(map(str,keep))))
                vals={title:centre[i] for i,(title,_)in enumerate(comparisons)}
                if family=='loss':
                    assert abs(sum(centre[:4])-vals['full/path'])<1e-12
                    assert abs(sum(centre[:3])-vals['ignore/path'])<1e-12
                if family=='route':
                    for arm in ['path','timer']:
                        terms=[arm+'_'+k for k in ['rtt_pin_160','route_x_rtt_160','buffer_auto_60']]
                        assert abs(sum(vals[k] for k in terms)-vals[arm+'_observed'])<1e-12
    return out
