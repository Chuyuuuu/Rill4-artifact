"""Format the timing contrasts and absolute rates from controlled trials."""
from records import TEX
from estimation import table
from timing import DELAY
from outcomes import DISPLAY
import charts

def paired_host_table(times):
    idx={(r['series'],r['profile'],r['comparison']):r for r in times if r['metric']=='goodput'}
    out=[]
    for profile,delay in DELAY.items():
        row=[delay]
        for comparison in ('timer/path','full/timer'):
            for series in ('timing','timingrep'):
                d=idx[series,profile,comparison]
                key='adjusted_' if d['family_size']==2 else ''
                row.append(f"${d['effect']:+.2f}~[{d[key+'low']:.2f},{d[key+'high']:.2f}]$")
        out.append(row)
    (TEX/'auto/paired-hosts.tex').write_text(table(out))

def absolute_rates(cells):
    # 时延试验与路径数对照来自独立批次。按试验、条件、干预三项一起取数。
    idx={(c['experiment'],c['profile'],c['arm']):c for c in cells}
    assert len(idx)==len(cells)
    for name,n in [('timing',48),('timingrep',32)]:
        for p in DELAY:
            for arm in ('path','timer','full'):
                c=idx[name,p,arm]
                assert c['n']==c['ok']==n and c['incomplete']==0
    charts.rates(DELAY,idx)
    rows=[]
    for p in ('even','skew','both1','both5','burst','common'):
        line=[DISPLAY[p]]
        for arm in ('a','b','full','std','sp','mp','spc','mpc'):
            c=idx['pico',p,arm]
            missing=2 if (p,arm)==('burst','spc') else 0
            assert c['n']==20 and c['ok']==20-missing and c['incomplete']==missing
            line.append(f"{c['median_mbps']:.2f}"+(r'\rlap{\textsuperscript{*}}' if missing else ''))
        rows.append(line)
    (TEX/'auto/transport-rates.tex').write_text(table(rows,(2,5)))
