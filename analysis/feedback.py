"""Primary estimands and sensitivity to changing workload, queue, and feedback."""
import numpy as np
from records import groups,write_csv,TEX
from estimation import block_matrix,contrast,contiguous,count_ratio,table,tex_ci
from outcomes import ORDER,by_arm,cost,cpu,reverse,rev_pkts,rate,retries
import charts

OUT=TEX/'auto'
OUT.mkdir(exist_ok=True,parents=True)
CONTRASTS=[('full','path'),('full','ignore'),('ignore','path'),('full','cum')]
LABELS={'full':'Full','path':'Path','ignore':'Ignore','cum':'Prefix'}
METRICS=dict(goodput=rate,offered=cost,cpu=cpu,reverse=reverse,return_frames=rev_pkts,
             retry_count=lambda x:x['s']['retry'],out_of_order_kib=lambda x:x['c']['peak_oo']/1024)

def effects(rows,pairs,measures):
    series={k['experiment']for k in rows}
    assert len(series)==1
    name=next(iter(series))
    output=[]
    conds=[k for k in ORDER if any(r['profile']==k for r in rows)]
    for x,y in pairs:
        for tag,metric in measures.items():
            delta=block_matrix(rows,conds,metric,x,y)
            assert np.isfinite(delta).all(),(name,tag,x,y)
            base=dict(series=name,numerator=x,denominator=y,metric=tag)
            for j,pr in enumerate(conds):
                entry=contrast(delta[:,j],simultaneous=len(conds))
                output.append(dict(**base,profile=pr,**entry))
            overall=contrast(delta.mean(axis=1))
            output.append(dict(**base,profile='all',**overall))
            if name=='feedback' and tag=='goodput':
                for span in (2,4):
                    clustered=contiguous(delta.mean(axis=1),span)
                    output.append(dict(**base,profile='adjacent'+str(span),**clustered))
    return output

def attr(rows):
    result=[]
    for (arm,),items in groups([r for r in rows if r['ok'] and 'retired' in r['s']],['arm']).items():
        for condition in ['all']+[p for p in ORDER if any(x['profile']==p for x in items)]:
            sub=[r for r in items if condition=='all' or r['profile']==condition]
            per=[]
            for (b,),rounds in groups(sub,['block']).items():
                per.append({key:sum(x['s'][key]for x in rounds)for key in
                  ('sources','retired','same','other','bits','reports','cancel','retry','cross','gt1','gt10','gt40','earlier')})
            out=dict(experiment=sub[0]['experiment'],profile=condition,arm=arm,count=len(sub))
            out.update({k:sum(r[k] for r in per)for k in per[0]})
            out.update(unmatched=out['retired']-out['same']-out['other'],
                       candidates=out['retired']-out['same'])
            for r in per:r['candidates']=r['retired']-r['same']
            for k,d,label,factor in [('same','retired','overlap_pct',100),('retired','sources','credited_pct',100),
                     ('candidates','sources','candidates_per_k',1000),('retry','sources','retry_per_k',1000),
                     ('cancel','sources','cancel_per_k',1000)]:
                if out[d]==0:continue
                if any(z[d]==0 for z in per):
                    out[label]=factor*out[k]/out[d]
                    continue
                ce=count_ratio([(z[k],z[d]) for z in per],factor)
                out.update({label:ce['effect'],label+'_low':ce['low'],label+'_high':ce['high']})
            result.append(out)
    return result

def primary(rows):
    # Zero is possible for retransmission counts and reordering bytes.
    # Use absolute differences for both and retain them in the detailed CSV.
    ratios=effects(rows,CONTRASTS,{k:f for k,f in METRICS.items()if k not in ('retry_count','out_of_order_kib')})
    absdiff=[]
    cells={(x['block'],x['profile'],x['arm']):x for x in rows}
    for x,y in CONTRASTS:
        for metric,func in [('retries_per_k',retries),('peak_oo_kib',METRICS['out_of_order_kib'])]:
            diffs=np.array([[func(cells[b,p,x])-func(cells[b,p,y]) for p in ORDER]for b in sorted({r['block']for r in rows})])
            for key,d in list(zip(ORDER,diffs.T))+[('all',diffs.mean(axis=1))]:
                absdiff.append(dict(numerator=x,denominator=y,metric=metric,profile=key,**contrast(d,scale=float)))
    write_csv('primary-relative.csv',ratios)
    write_csv('primary-absolute.csv',absdiff)
    matched=attr(rows)
    write_csv('primary-attribution.csv',matched)
    summary={d['profile']:d for d in by_arm(rows)if d['arm']=='full'}
    main={r['profile']:r for r in ratios if (r['numerator'],r['denominator'],r['metric'])==('full','path','goodput')}
    charts.overlap(summary,main)
    allrows={(r['numerator'],r['denominator'],r['metric']):r for r in ratios if r['profile']=='all'}
    out=[]
    for x,y in CONTRASTS:
        out.append([LABELS[x]+' / '+LABELS[y]]+[tex_ci(allrows[x,y,metric],2) for metric in ('goodput','offered','reverse')])
    (OUT/'primary.tex').write_text(table(out))
    return allrows

def secondary(frames):
    results=[]
    names=('deep','concurrent')
    for name in names:
        results.extend(effects(frames[name],CONTRASTS,{k:METRICS[k]for k in ('goodput','offered','cpu','reverse','return_frames')}))
    write_csv('sensitivity-relative.csv',results)
    write_csv('sensitivity-attribution.csv',[r for k in names for r in attr(frames[k])])
    return results

def matched_profiles(frames):
    """Give every implementation and workload the same condition weights."""
    from replicate import independently
    names={'feedback':'Primary','concurrent':'Four streams','deep':'Long queue'}
    profile=['even','skew','both5','ack20','burst','common']
    rows=[]
    primary_vectors={}
    for k in names:
        if k not in frames:continue
        runs=frames[k]
        for a,b in CONTRASTS:
            m=block_matrix(runs,profile,rate,a,b)
            assert np.isfinite(m).all()
            for level,v in [('equal',m[:,0]),('six',m.mean(axis=1))]:
                r=dict(series=k,scope=level,numerator=a,denominator=b,**contrast(v))
                if k=='feedback':
                    primary_vectors[a,b,level]=v
                elif (a,b,level) in primary_vectors:
                    extra=independently(v,primary_vectors[a,b,level])
                    r.update({'vs_primary_'+key:value for key,value in extra.items()})
                rows.append(r)
    write_csv('matched-sensitivity.csv',rows)
    return rows
