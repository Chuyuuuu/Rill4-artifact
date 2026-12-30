"""Paired, round-level effects. Never bootstrap packets, streams or symbols."""
from functools import lru_cache
import math
import numpy as np
from scipy.stats import t

NBOOT=20000
RNG_SEED=725031

@lru_cache(None)
def draw(n):
    # Each row of the matrix resamples all n rounds together across arms.
    rng=np.random.default_rng(RNG_SEED+n)
    return rng.integers(0,n,size=(NBOOT,n))

def interval(samples):
    return tuple(float(x) for x in np.percentile(samples,[2.5,97.5]))

def avg(x):
    return float(np.mean(x))

def median(x):
    return float(np.median(x))

def ratio_effect(x):
    return 100*math.expm1(float(x))

def contrast(differences,scale=ratio_effect,simultaneous=1):
    d=np.array(differences,dtype=float)
    assert d.ndim==1 and len(d)>1 and np.isfinite(d).all()
    n=len(d)
    center=d.mean()
    lo,hi=interval(d[draw(n)].mean(axis=1))
    error=t.ppf(1-.025/simultaneous,n-1)*d.std(ddof=1)/np.sqrt(n)
    return dict(n=n,effect=scale(center),low=scale(lo),high=scale(hi),
                adjusted_low=scale(center-error),adjusted_high=scale(center+error),
                median_effect=scale(np.median(d)),positive=int(np.sum(d>0)))

def count_ratio(pairs,multiplier=100):
    xy=np.array(pairs,dtype=np.float64)
    assert xy.ndim==2 and xy.shape[1]==2 and xy[:,1].sum()>0
    samples=xy[draw(len(xy))].sum(axis=1)
    assert (samples[:,1]>0).all()
    q=interval(multiplier*samples[:,0]/samples[:,1])
    return dict(n=len(xy),effect=multiplier*xy[:,0].sum()/xy[:,1].sum(),low=q[0],high=q[1])

def signed(x,digits=1):
    return ('+' if x>0 else '')+f'{x:.{digits}f}'

def tex_pct(x,decimal=1):
    return '$'+signed(x,decimal)+r'\%$'

def tex_ci(e,decimal=1):
    return ('$'+signed(e['effect'],decimal)+r'\%$~$['+
            f"{e['low']:.{decimal}f}, {e['high']:.{decimal}f}"+']$')

def table(rows,spaces=()):
    lines=[]
    for i,r in enumerate(rows):
        if i in spaces:lines.append(r'\addlinespace[2pt]')
        lines.append(' & '.join(str(y)for y in r)+r' \\')
    return '\n'.join(lines)+'\n'

def block_matrix(rows,conditions,metric,arm,ref):
    block_ids=sorted(set(r['block']for r in rows))
    data={(r['block'],r['profile'],r['arm']):r for r in rows if r['ok']}
    matrix=[]
    for b in block_ids:
        out=[]
        for key in conditions:
            x=data.get((b,key,arm));y=data.get((b,key,ref))
            if x is None or y is None:out.append(np.nan);continue
            out.append(math.log(metric(x)/metric(y)))
        matrix.append(out)
    return np.array(matrix)

def contiguous(scores,span=4):
    # Non-overlapping groups of adjacent rounds preserve short-run drift.
    x=np.asarray(scores)
    assert len(x)%span==0
    return contrast(x.reshape((-1,span)).mean(axis=1))
