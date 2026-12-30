"""Post hoc Return 20 sensitivity. Keep all arms of each flagged block together."""
from collections import defaultdict
import numpy as np
import records as rec
import factor_records as fr

def evaluate(names=None,save=True):
    out=[]
    detail=[]
    for name in ['feedback','returnguest','factorremote']:
        if name!='feedback' and names and name not in names:continue
        if name=='feedback':
            records=rec.line_records(rec.DATA/'lab/feedback.jsonl.gz')
            intervals=rec.line_records(rec.DATA/'clock/feedback.jsonl.gz')
        else:
            records=rec.line_records(fr.DIR/(name+'.records.jsonl.gz'))
            intervals=rec.line_records(fr.DIR/(name+'.clock.jsonl.gz'))
        groups=defaultdict(dict)
        flags=defaultdict(dict)
        assert len(records)==len(intervals)
        for i,(r,t) in enumerate(zip(records,intervals),1):
            assert (i,r['profile'],r['arm'])==(t['ordinal'],t['profile'],t['arm'])
            if r['profile']!='ack20':continue
            assert t['poll_period_us']==10000 and (t['max_excess_us']>=50000)==(t['ge50ms']>0)
            b=r['block']
            key=r['arm']+'_'+r.get('policy','auto')
            flags[b][key]=t['max_excess_us']
            if r.get('policy','auto')=='auto' and r['ok']:
                groups[b][r['arm']]=np.log(8*r['bytes']/r['elapsed_us'])
        for b in sorted(flags):
            g=groups[b]
            if not {'path','full','ignore'}<=set(g):continue
            x,y=g['ignore']-g['path'],g['full']-g['ignore']
            high=max(flags[b].values())
            detail.append(dict(series=name,block=b,flag=int(high>=50000),max_poll_us=high,
                flagged_arms=' '.join(k for k,v in flags[b].items() if v>=50000),
                log_ignore_path=x,log_full_ignore=y,log_full_path=x+y))
        for mode in ['all','unflagged']:
            rows=[d for d in detail if d['series']==name and (mode=='all' or not d['flag'])]
            titles=['ignore_path','full_ignore','full_path']
            mat=np.array([[item['log_'+k] for k in titles]for item in rows])
            n=len(mat)
            assert n>=2
            rng=np.random.default_rng(723033)
            low,high=np.quantile(mat[rng.integers(n,size=(20000,n))].mean(1),[.025,.975],axis=0)
            leave=(mat.sum(0)-mat)/(n-1)
            for i,k in enumerate(titles):
                vals=100*np.expm1([mat[:,i].mean(),low[i],high[i],np.median(mat[:,i]),leave[:,i].min(),leave[:,i].max()])
                out.append(dict(series=name,subset=mode,n=n,contrast=k,estimate=vals[0],lo=vals[1],hi=vals[2],
                    median=vals[3],leave_one_min=vals[4],leave_one_max=vals[5],
                    shared_ignore_correlation=np.corrcoef(mat.T)[0,1],
                    ignore_slowest=int(((mat[:,0]<0)&(mat[:,1]>0)).sum())))
    if save:
        rec.write_csv('return-sensitivity.csv',out)
        rec.write_csv('return-rounds.csv',detail)
    return out
