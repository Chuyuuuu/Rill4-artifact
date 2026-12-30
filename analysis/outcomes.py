"""Common link, process and transport summaries for all controlled series."""
from records import groups,study,write_csv,PLANS
from estimation import avg, median, np

ORDER=['even','even5','skew','both1','both5','both10','data5','ack5','ack20','burst','common','common5']
DISPLAY=dict(zip(ORDER,['Equal','Equal 5','Skew','Symmetric 1','Symmetric 5','Symmetric 10',
                       'Forward 5','Return 5','Return 20','Burst','Shared','Shared 5']))
def count_net(r,kind,direction=''):
    return sum(q[kind]for dev,q in r['net'].items()if dev.startswith(direction))

def cost(r):
    return count_net(r,'offered')/r['bytes']

def cpu(r):
    return (r['s']['cpu_us']+r['c']['cpu_us'])*.001/(r['bytes']/(1<<20))

def reverse(r):
    return count_net(r,'offered','rev')/(r['bytes']/(1<<20))/1024

def rev_pkts(r):
    return count_net(r,'attempts','rev')/(r['bytes']/(1<<20))

def rate(r):
    return r['mbps']

def retries(r):
    return 1000*r['s']['retry']/r['s']['sources']

def fraction_b(r):
    fwd=count_net(r,'offered','fwd')
    return 100*r['net']['fwd1']['offered']/fwd if 'fwd1' in r['net'] else None

def by_arm(rows):
    summaries=[]
    for (experiment,profile,arm),items in groups(rows,('experiment','profile','arm')).items():
        good=[r for r in items if r['ok']]
        n=len(items)
        cell=dict(experiment=experiment,profile=profile,arm=arm,n=n,ok=len(good),incomplete=n-len(good))
        if good:
            speeds=[r['mbps'] for r in good]
            cell.update(median_mbps=median(speeds),q25_mbps=float(np.percentile(speeds,25)),
                        q75_mbps=float(np.percentile(speeds,75)),
                        median_ms=median([r['elapsed_us']/1000 for r in good]),
                        median_deadline_ms=median([r['elapsed_us']/1000 if r['ok']else r['timeout']*1000 for r in items]))
            if 'first_us' in good[0]:
                cell['median_first_ms']=median([r['first_us']/1000 for r in good])
            if 's' in good[0]:
                cell.update(median_cpu_ms_mib=median([cpu(r)for r in good]))
            if 'net' in good[0]:
                cell.update(median_offered_B_per_B=median([cost(r) for r in good]),
                            median_return_KiB_MiB=median([reverse(r) for r in good]),
                            median_return_frames_MiB=median([rev_pkts(r)for r in good]))
                if fraction_b(good[0]) is not None:
                    cell['median_B_pct']=median([fraction_b(r)for r in good])
                for side in ('fwd','rev'):
                    attempts=sum(count_net(r,'attempts',side)for r in good)
                    drops=sum(count_net(r,'drops',side)for r in good)
                    cell[side+'_attempted']=attempts
                    cell[side+'_dropped']=drops
                    cell[side+'_drop_pct']=100*drops/attempts
            if 'retired' in good[0].get('s',{}):
                total=lambda key:sum(r['s'][key]for r in good)
                retired=total('retired')
                same=total('same')
                other=total('other')
                src=total('sources')
                cell.update(sources=src,retired=retired,same=same,other=other,unmatched=retired-same-other,
                    same_pct=(100*same/retired if retired else None),net_candidates_per_k=1000*(retired-same)/src,
                    cancels=total('cancel'),bitmap=total('bits'),reports=total('reports'),
                    later1=total('gt1'),later10=total('gt10'),later40=total('gt40'),earlier=total('earlier'),
                    retries=total('retry'),lane_change=total('cross'),
                    median_retries_per_k=median([retries(r)for r in good]),
                    rx_rejects=sum(r['c']['dup']for r in good),median_peak_oo_KiB=median([r['c']['peak_oo']/1024 for r in good]))
                if 'formed_syms' in good[0]['c']:
                    for metric in ('formed_syms','formed_paths','formed_sym_bytes','formed_path_bytes'):
                        cell[metric]=sum(r['c'][metric] for r in good)
        summaries.append(cell)
    return summaries

def summarize_all(data):
    cells=[]
    outcomes=[]
    issues=[]
    coverage=[]
    for k,v in data.items():
        cells+=by_arm(v)
        for (arm,),records in groups(v,['arm']).items():
            n=len(records)
            ok=sum(r['ok'] for r in records)
            outcomes.append(dict(experiment=k,arm=arm,attempted=n,complete=ok,incomplete=n-ok))
            for x in records:
                if not x['ok']:
                    issues.append(dict(experiment=k,arm=arm,condition=x['profile'],round=x['block'],
                                start_utc=x['start_utc'],stage=x['stage'],reason=x['reason']))
            with_meter=[r for r in records if r['ok']and 'net'in r]
            if with_meter:
                counts=[c for x in with_meter for c in x['net'].values()]
                errors=[abs(c['attempts']-c['packets']-c['drops']) for c in counts]
                coverage.append(dict(experiment=k,arm=arm,rows=len(with_meter),
                    max_frame_discrepancy=max(errors),abs_frame_discrepancy=sum(errors),
                    frames=sum(c['attempts'] for c in counts),queue_nonempty=sum(x['qend']>0 for x in with_meter)))
    write_csv('lab-cells.csv',cells)
    write_csv('lab-outcomes.csv',outcomes)
    if issues:write_csv('lab-incomplete.csv',issues)
    write_csv('lab-counter-audit.csv',coverage)
    return cells
if __name__=='__main__':
    summarize_all({k:study(k)for k in PLANS})
