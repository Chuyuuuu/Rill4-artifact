"""How far apart are paired effects measured in two independent executions?"""
import numpy as np
from estimation import interval,block_matrix,ratio_effect,contrast,NBOOT
from outcomes import rate,reverse,cost
from records import write_csv
from timing import DELAY

def independently(a,b):
    # The index for one experiment has no meaning in the other one.
    rng=np.random.default_rng(972014)
    da=a[rng.integers(0,len(a),(NBOOT,len(a)))].mean(axis=1)
    db=b[rng.integers(0,len(b),(NBOOT,len(b)))].mean(axis=1)
    lo,hi=interval(da-db)
    return dict(effect=ratio_effect(a.mean()-b.mean()),low=ratio_effect(lo),high=ratio_effect(hi))

def compare(guest,remote):
    assert guest[0]['experiment']=='timingrep' and remote[0]['experiment']=='timing'
    pairs=[('timer','path'),('full','timer'),('full','path'),('piggy','path')]
    profiles=list(DELAY)
    result=[]
    for x,y in pairs:
        for measure,func in [('goodput',rate),('return_kib',reverse),('total',cost)]:
            mats=[block_matrix(rows,profiles,func,x,y) for rows in (guest,remote)]
            for j,condition in enumerate([*profiles,'all']):
                a,b=[m[:,j] if j<len(profiles) else m.mean(axis=1) for m in mats]
                a,b=a[np.isfinite(a)],b[np.isfinite(b)]
                if min(len(a),len(b))<2:continue
                v=dict(guest=guest[0]['experiment'],remote=remote[0]['experiment'],
                       profile=condition,metric=measure,comparison=x+'/'+y)
                for label,data in [('guest',a),('remote',b)]:
                    z=contrast(data)
                    for key in ('n','effect','positive','low','high'):v[label+'_'+key]=z[key]
                v.update(independently(a,b))
                result.append(v)
    return result

def analyze(frames):
    out=compare(frames['timingrep'],frames['timing'])
    write_csv('between-experiments.csv',out)
    return out
