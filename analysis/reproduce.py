"""Run all checks and rebuild all reported results without any network access."""
import argparse
import re
import records as rec

if not __debug__:
    raise SystemExit('Run Python without -O to keep data validation enabled.')

GUEST={'feedback','deep','concurrent','timingrep'}
SERIES={
    'feedback':'Feedback mechanisms',
    'timing':'Deadline and field',
    'timingrep':'Deadline and field replication',
    'deep':'Long queue and lower initial rate',
    'concurrent':'Four concurrent streams',
    'pico':'HTTP/3 and tunnel controls',
}
CHECKS=rec.DATA/'checksums.sha256'

def verify_files():
    signed=set()
    for l in CHECKS.read_text(encoding='ascii').splitlines():
        value,rel=l.split('  ',1)
        assert re.fullmatch(r'[a-f0-9]{64}',value)
        file=rec.DATA/rel
        assert file.resolve().is_relative_to(rec.DATA.resolve()) and file.is_file()
        assert file not in signed and rec.HASH(file)==value,rel
        signed.add(file)
    raw={x for x in rec.DATA.rglob('*')if x.is_file() and x!=CHECKS and not x.name.startswith('.')}
    assert raw==signed,raw^signed
    rec.validate_sources()
    assert set(SERIES)==set(rec.PLANS)
    assert {p.name.split('.')[0]for p in (rec.DATA/'clock').glob('*.jsonl.gz')}==GUEST
    assert {p.name.split('.')[0]for p in (rec.DATA/'lab').glob('*.jsonl.gz')}==set(SERIES)|{'calibration','calremote'}
    import trace_records
    import factor_records
    import extension
    extra=trace_records.inputs()|factor_records.inputs()|extension.inputs()
    assert len(signed)==13+len(extra) and extra<=signed
    print(len(signed),'input files verified')

def audit():
    import checklinks
    import scheduling
    verify_files()
    calibration=[checklinks.calibration(k)for k in ('calibration','calremote')]
    print('link calibration',sum(map(len,calibration)),'runs')
    frames={}
    for name in SERIES:
        rows=rec.study(name)
        if name in GUEST:scheduling.check(name,rows)
        frames[name]=rows
        print(name,len(rows),'trials,',sum(not r['ok']for r in rows),'incomplete',flush=True)
    return frames,calibration

def inventory(data):
    from estimation import table
    summary=[]
    tab=[]
    import trace_records
    follow={k:'Startup multiplier' for k in trace_records.PLAN['series']}
    import factor_records
    new={'returnguest':'Return 20, six arms','factorremote':'Route, loss and scheduler','strictclient':'All return frames on A','routewan':'Cross-site replication'}
    import extension
    for k,title in {**SERIES,**follow,**new,**extension.LABELS}.items():
        if k in extension.LABELS:v=extension.records(k)
        elif k in new:v=rec.line_records(factor_records.DIR/(k+'.records.jsonl.gz'))
        elif k in follow:v=rec.line_records(trace_records.DIR/(k+'.records.jsonl.gz'))
        else:v=data[k]
        rounds=len(set(r['block']for r in v))
        count=len(v)
        good=sum(x['ok'] for x in v)
        n=len({r['profile'] for r in v})
        arms=[len(a)for a in rec.groups(v,['profile','block']).values()]
        armstr=str(max(arms)) if min(arms)==max(arms) else f'{min(arms)}--{max(arms)}'
        host='Guest' if k in GUEST or k in extension.LABELS or k in ('triggerguest','returnguest') else ('Two sites' if k=='routewan' else 'Client' if k=='strictclient' else 'Remote')
        summary.append(dict(experiment=k,host=host,description=title,rounds=rounds,
                     conditions=n,min_arms=min(arms),max_arms=max(arms),attempted=count,completed=good,
                     first_start=min(r['start_utc']for r in v),last_start=max(r['start_utc']for r in v),
                     requested_bytes=sum(r['size']*r['streams']for r in v),
                     verified_bytes=sum(r['bytes'] for r in v if r['ok'])))
        tab.append([title,host,rounds,n,armstr,f'{count:,}',count-good])
    rec.write_csv('lab-inventory.csv',summary)
    n=sum(x['attempted']for x in summary)
    lost=n-sum(x['completed']for x in summary)
    (rec.TEX/'auto/inventory.tex').write_text(table(tab,(3,5,6,8,11))+r'\midrule'+'\n'+
         table([['Total','','','','',f'{n:,}',lost]]))
    print(n,'trial attempts,',lost,'incomplete')

def reduce(frames,calibration):
    import charts,checklinks,controls,feedback,outcomes,scheduling,timing
    import replicate,publication,baseline
    (rec.TEX/'auto').mkdir(exist_ok=True,parents=True)
    inventory(frames)
    charts.architecture()
    charts.example()
    for runs in calibration:checklinks.analyze(runs)
    cells=outcomes.summarize_all(frames)
    feedback.primary(frames['feedback'])
    feedback.secondary(frames)
    feedback.matched_profiles(frames)
    scheduling.evaluate(frames)
    times=timing.analyze(frames)
    replicate.analyze(frames)
    controls.baselines(frames)
    publication.paired_host_table(times)
    publication.absolute_rates(cells)
    baseline.analyze(frames)
    print('Rebuilt CSV results, LaTeX tables and vector figures.')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-only',action='store_true',help='Verify inputs and schedules without writing results.')
    args=parser.parse_args()
    data=audit()
    import trace_results
    diagnostic=trace_results.reduce_all(save=not args.check_only)
    import factor_results
    samples=None if args.check_only else {}
    factorial=factor_results.reduce_all(save=not args.check_only,plot_runs=samples)
    import extension
    study=extension.reduce_all(save=not args.check_only)
    if not args.check_only:
        import extension_plot
        extension_plot.publish(*study)
        import factor_display
        factor_display.publish(*factorial)
        import field_plot
        field_plot.publish(samples,factorial[2])
        import factor_view
        factor_view.write(factorial[0],factorial[1],factorial[3],samples)
        import trace_display
        trace_display.publish(*diagnostic)
        reduce(*data)

if __name__=='__main__':main()
