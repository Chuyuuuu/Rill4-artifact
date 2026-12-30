"""Show both RTTs using the same axes. Samples are whole transfers, never selected traces."""
import numpy as np
from charts import plt,grid,save,Line2D,BLUE,TEAL,AMBER
from estimation import table
from trace_results import GROUPS,START,STOP
import records as rec

def plot(bins,host='remote'):
    styles=[('normal','path','Path',AMBER,'-'),('normal','timer','Timer',TEAL,'-'),
            ('omit','path','Path without startup multiplier',BLUE,(0,(3.4,2)))]
    measures=[('cumulative_ack','ACK records\nsent', [0,70,140]),
              ('target_mbps','Rate target\n(Mbit/s)',[0,50,100]),
              ('sent_mbps','UDP writes\n(Mbit/s)',[0,50,100]),
              ('fwd_frames','Resident frames\nper path',[0,75,150])]
    fig,axes=plt.subplots(4,2,sharex=True,sharey='row',figsize=(7,3.56))
    fig.subplots_adjust(left=.17,right=.981,top=.825,bottom=.124,wspace=.092,hspace=.185)
    for j,pr in enumerate(['even','b60']):
        axes[0,j].set_title(('(a)   40/40 ms','(b)   40/60 ms')[j],pad=6)
        for i,(k,title,marks) in enumerate(measures):
            a=axes[i,j]
            if not j:a.set_ylabel(title,rotation=0,ha='right',va='center',labelpad=8,fontsize=7.4)
            a.set_xlim(0,700)
            a.set_xticks([0,100,200,300,400,500,600,700])
            a.set_yticks(marks)
            grid(a,'y')
            a.axvspan(START,STOP,color='#EAF0F4',lw=0,zorder=-1)
            for cond,arm,label,color,style in styles:
                v=[x for x in bins if x['host']==host and x['profile']==pr
                   and x['arm']==arm and x['condition']==cond]
                x=[item['end_ms'] for item in v]
                y=[item[k] for item in v]
                if i in [1,2] and cond=='normal':
                    a.fill_between(x,[r[k+'_p25'] for r in v],[r[k+'_p75']for r in v],
                                   alpha=.12,color=color,lw=0)
                a.plot(x,y,ls=style,lw=1.32 if cond=='normal' else 1.15,color=color)
            a.set_ylim(0,max(a.get_ylim()[1],[155,115,105,185][i]))
            a.tick_params(pad=2)
            if i==3:a.set_xlabel('Time from request start (ms)',fontsize=7.6)
    fig.legend(handles=[Line2D([0],[0],ls=style,lw=1.6,color=color,label=title)
               for _,_,title,color,style in styles],loc='upper center',
               ncol=3,bbox_to_anchor=(.537,1.002),handlelength=2.35,columnspacing=2.5)
    save(fig,'startup')

def publish(rows,summary,effects,bins):
    (rec.TEX/'auto').mkdir(exist_ok=True,parents=True)
    out=[]
    for host,pr in GROUPS:
        p,t=[next(v for v in summary if v['host']==host and v['profile']==pr and
                  v['condition']=='normal' and v['arm']==arm) for arm in ('path','timer')]
        eff={e['contrast']:e for e in effects if e['host']==host and e['profile']==pr}
        z=eff['interaction']
        def pct(x):return '$'+f'{x:+.2f}'+'$'
        out.append([host.capitalize(),'40/40' if pr=='even' else '40/60',f"{t['session_lead_records']:g}",
              f"{t['lead_ms']:.2f}",p['factors_2'],t['factors_2'],f"{p['window_sent_mbps']:.1f}",
              f"{t['window_sent_mbps']:.1f}",pct(eff['Timer_Path_normal']['effect']),
              pct(eff['Timer_Path_omit']['effect']),
              pct(z['effect'])+r'~$['+f"{z['adjusted_low']:.2f},{z['adjusted_high']:.2f}"+']$'])
    (rec.TEX/'auto/startup.tex').write_text(table(out,(2,)))
    plot(bins)
