"""Post hoc accounting for the existing timing trials. No simulation or resampling."""
import math
from statistics import fmean, stdev
from scipy.stats import t
from estimation import table
from records import TEX, write_csv
from timing import ARMS, DELAY

def paired(values, log=False):
    """Pointwise Student limits on round differences or log ratios."""
    n=len(values)
    m=fmean(values)
    h=float(t.ppf(.975,n-1))*stdev(values)/math.sqrt(n)
    def scale(x):
        return 100*math.expm1(x) if log else x
    return dict(n=n,mean=scale(m),low=scale(m-h),high=scale(m+h),
                positive=sum(x>0 for x in values))

def gm(xs):
    return math.exp(fmean(map(math.log,xs)))

def by_profile(rows, n):
    # 同一轮的条件顺序随机。按轮和条件配对，不能用文件行号或跨主机编号。
    cells={(r['block'],r['profile'],r['arm']):r for r in rows}
    assert len(cells)==len(rows)==n*len(DELAY)*len(ARMS)
    grid={}
    for p,d in DELAY.items():
        for arm in ARMS:
            trials=[cells[b,p,arm] for b in range(1,n+1)]
            for r in trials:
                assert r['ok'] and 0<r['first_us']<r['elapsed_us']
                assert r['streams']==1 and r['bytes']==r['size']==4<<20
                assert (r['rate'],r['initial'],r['queue'])==(24,40,60)
                assert r['limits']==[160,120+d]*2
            grid[p,arm]=trials
    return grid

def split_time(r):
    first=r['first_us']
    total=r['elapsed_us']
    c=r['c']
    return dict(first_ms=first/1000,remaining_ms=(total-first)/1000,total_ms=total/1000,
                lane_checks=c['lane_due'],session_checks=c['session_due'],
                due_checks=c['lane_due']+c['session_due'],lane_reports=c['formed_paths'],
                return_frames=sum(r['net'][d]['attempts'] for d in ('rev0','rev1')))

def accounting(series, grid):
    result=[]
    for p,d in DELAY.items():
        pairs=[(split_time(x),split_time(y)) for x,y in
               zip(grid[p,'path'],grid[p,'timer'],strict=True)]
        # 同一对传输的两个阶段使用同一个对数均值权重。相等时取连续极限。
        for a,b in pairs:
            total=a['total_ms']-b['total_ms']
            log_ratio=math.log1p(total/b['total_ms'])
            weight=log_ratio/total if total else 1/b['total_ms']
            for side in (a,b):
                for phase in ('first','remaining','total'):
                    side['log_'+phase]=weight*side[phase+'_ms']
            assert math.isclose(log_ratio,sum(a[k]-b[k] for k in ('log_first','log_remaining')),
                                abs_tol=1e-14)
        # 时间差按 Path 减 Timer 记，正值是节省。事件计数按 Timer 减 Path 记。
        for metric in pairs[0][0]:
            x,y=('path','timer') if metric.endswith('_ms') or metric.startswith('log_') else ('timer','path')
            sign=1 if x=='path' else -1
            diff=[sign*(a[metric]-b[metric]) for a,b in pairs]
            result.append(dict(series=series,profile=p,b_ms=d,metric=metric,
                               difference=x+'-'+y,**paired(diff)))
    return result

def shares(rows):
    def total(d,k):
        return sum(r['net'][d][k] for r in rows)
    a=total('rev0','attempts')
    b=total('rev1','attempts')
    u=total('fwd0','offered')
    v=total('fwd1','offered')
    return dict(return_frames_a=a,return_frames_total=a+b,return_a_pct=100*a/(a+b),
                forward_bytes_b=v,forward_bytes_total=u+v,forward_b_pct=100*v/(u+v))

def compare(series,grid):
    result=[]
    shifts={}
    for arm in ARMS:
        row=dict(series=series,arm=arm)
        g=[]
        for p in ('even','b60'):
            trials=grid[p,arm]
            d=DELAY[p]
            speeds=[8*r['bytes']/r['elapsed_us'] for r in trials]
            g.append(speeds)
            row[f'gm_{d}']=gm(speeds)
            row[f'limit_b_{d}']=trials[0]['limits'][1]
            row.update({f'{k}_{d}':v for k,v in shares(trials).items()})
        shifts[arm]=[math.log(v/u) for u,v in zip(*g,strict=True)]
        row.update(paired(shifts[arm],log=True))
        assert math.isclose(1+row['mean']/100,row['gm_60']/row['gm_40'])
        result.append(row)
    # 同一轮先算差，再算区间，保留两个策略之间的协方差。
    contrast=[x-y for x,y in zip(shifts['path'],shifts['timer'],strict=True)]
    result.append(dict(series=series,arm='path/timer',**paired(contrast,log=True)))
    return result

def analyze(frames):
    shifts=[]
    stages=[]
    tab=[]
    for series,label,n in (('timing','Remote',48),('timingrep','Guest',32)):
        grid=by_profile(frames[series],n)
        stages+=accounting(series,grid)
        rows=compare(series,grid)
        shifts+=rows
        for r in rows:
            if r['arm'] not in ('path','timer','piggy','full'):
                continue
            tab.append([label if r['arm']=='path' else '',r['arm'].title(),
                        f"{r['gm_40']:.2f}",f"{r['gm_60']:.2f}",
                        '$'+f"{r['mean']:+.2f}~[{r['low']:.2f},{r['high']:.2f}]$",
                        f"{r['positive']}/{n}",
                        *[f"{r[key+'_'+str(d)]:.1f}" for key in ('return_a_pct','forward_b_pct')
                          for d in (40,60)]])
    assert len(tab)==8
    write_csv('profile-shifts.csv',shifts)
    write_csv('phase-accounting.csv',stages)
    (TEX/'auto/profile-shifts.tex').write_text(table(tab,(4,)))
