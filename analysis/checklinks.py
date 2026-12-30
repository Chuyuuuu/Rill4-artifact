"""Verify the randomized low-load validation sequence and observed network conditions."""
import random
from records import DATA,EXP,HASH,line_records,groups,write_csv,lab
from outcomes import ORDER
from estimation import median

def calibration(name='calibration'):
    assert name in ('calibration','calremote')
    rows=line_records(DATA/'lab'/(name+'.jsonl.gz'))
    rng=random.Random(391909 if name=='calibration' else 391917)
    i=0
    for block in range(1,5):
        names=[k for k in lab.PROFILES if k in ORDER]
        rng.shuffle(names)
        for j,pr in enumerate(names,1):
            row=rows[i]
            assert row['build']==HASH(EXP/'calibration.py')
            assert row['ok'] and row['experiment']==name
            assert (row['block'],row['profile'],row['order'],row['seed'])==(block,pr,j,rng.randrange(1,2**30))
            i+=1
            for key in ('fwd4','fwd6','rev4','rev6'):
                x=row[key]
                assert x['tx']==4096 and x['rx']+sum(x['runs'])==x['tx']
                assert 0<x['minimum_us']<=x['median_us']<=x['p95_us']
                assert all(z>=1 for z in x['runs'])
    assert len(rows)==i==48
    return rows

def analyze(rows):
    name=rows[0]['experiment']
    out=[]
    for p in ORDER:
        a,b,fw,rev,shared,burst=lab.PROFILES[p]
        subset=[r for r in rows if r['profile']==p]
        for direction in ['fwd','rev']:
            for family in ['4','6']:
                observations=[x[direction+family] for x in subset]
                runs=[n for x in observations for n in x['runs']]
                tx=sum(x['tx']for x in observations)
                lost=sum(runs)
                target=(a if family=='4' else b)/2
                item=dict(profile=p,direction=direction,family=family,configured_one_way_ms=target,
                    configured_loss_pct=fw if direction=='fwd' else rev,burst=int(burst),shared=int(shared),
                    n=len(observations),tx=tx,missing=lost,observed_loss_pct=100*lost/tx,
                    episodes=len(runs),mean_run=lost/len(runs) if runs else None,max_run=max(runs,default=0),
                    min_ms=min(x['minimum_us'] for x in observations)/1e3,
                    median_of_medians_ms=median([x['median_us'] for x in observations])/1e3,
                    median_of_p95s_ms=median([x['p95_us'] for x in observations])/1e3,
                    max_send_lag_ms=max(x['tx_max_lag_us'] for x in observations)/1e3)
                item['median_error_ms']=item['median_of_medians_ms']-target
                out.append(item)
    write_csv(name+'-cells.csv',out)
    totals=[]
    for (p,burst),sub in sorted(groups(out,['configured_loss_pct','burst']).items()):
        total=lambda key:sum(x[key]for x in sub)
        miss,tx,episodes=map(total,['missing','tx','episodes'])
        totals.append(dict(loss_pct=p,burst=burst,datagrams=tx,missing=miss,observed_loss_pct=100*miss/tx,
                      runs=episodes,mean_run=miss/episodes if episodes else None,
                      longest_run=max(x['max_run']for x in sub)))
    write_csv(name+'-loss.csv',totals)
    return out,totals

if __name__=='__main__':
    for name in ('calibration','calremote'):analyze(calibration(name))
