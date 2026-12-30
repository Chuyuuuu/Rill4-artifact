"""Paired HTTP/3 and tunnel controls on the second host."""
import math
from records import groups,write_csv
from outcomes import rate,cost,reverse,count_net
from estimation import contrast

PAIRS={
    'pico':[('mp','sp'),('mpc','spc'),('full','std'),('full','a'),('full','b'),
            ('full','mp'),('full','mpc'),('mp','mpc')],
}
def penalized(r):
    if r['ok']:return r['mbps']
    return 8*r['streams']*r['size']/(r['timeout']*1e6)

def compare(rows,name):
    out=[]
    for x,y in PAIRS[name]:
        for (profile,),sub in groups(rows,['profile']).items():
            lookup={(r['block'],r['arm']):r for r in sub}
            assert {x,y}<={r['arm']for r in sub}
            rounds=sorted({r['block']for r in sub})
            pairs=[(lookup[block,x],lookup[block,y])for block in rounds]
            kept=[(u,v)for u,v in pairs if u['ok']and v['ok']]
            for key,fn in [('goodput',rate),('deadline_goodput',penalized),('offered',cost),('reverse',reverse)]:
                items=pairs if fn==penalized else kept
                if len(items)<2:continue
                score=[math.log(fn(left)/fn(right)) for left,right in items]
                out.append(dict(series=name,profile=profile,numerator=x,denominator=y,
                            metric=key,scheduled=len(pairs),complete_pairs=len(kept),**contrast(score)))
    return out

def baselines(frames):
    effects=[]
    audit=[]
    for name in PAIRS:
        rows=frames[name]
        effects+=compare(rows,name)
        for (profile,arm),items in groups(rows,['profile','arm']).items():
            good=[r for r in items if r['ok']]
            two=any('fwd1'in r['net']for r in good)
            audit.append(dict(experiment=name,profile=profile,arm=arm,scheduled=len(items),complete=len(good),
                    validated_two=sum(int(r.get('validated',0)==2)for r in items),
                    ended_two=sum(int(r.get('end_paths',0)==2)for r in good),
                    fwd_separate=int(two),both_links_above_1pct=sum(
                    0.01<r['net']['fwd1']['offered']/count_net(r,'offered','fwd')<.99
                    for r in good)if two else None))
    write_csv('controls-paired.csv',effects)
    write_csv('controls-setup.csv',audit)
    return effects
