"""Paper figures and tables for the route, Return 20 and gate controls."""
import numpy as np
import records as rec
from charts import plt,grid,save,Line2D,BLUE,TEAL,AMBER,GREY
from estimation import table
from factor_records import lab
from factor_effects import LOSS

TITLES={'even':'40/40','b60':'40/60','skew':'40/160','ack20':'Return 20'}
POLICY={'joint':'Joint','loss':'Loss','hold':'Hold','slack':'Slack'}
DASH=(0,(4.1,1.8))
DOT=(0,(1.8,1.8))
PURPLE='#704185'

def curves_plot(bins,scheduler=False):
    if scheduler:
        styles=[('full','auto',0,'Full',GREY,'-'),('full','slack',0,'Slack',BLUE,DOT),
                ('full','loss',0,'Loss',AMBER,DASH),('full','hold',0,'Hold',PURPLE,(0,(5,1.7,1,1.7))),
                ('full','joint',0,'Joint',TEAL,'-')]
        panels=[('even','(a)   Equal'),('ack20','(b)   Return 20')]
        measures=[('ack_count','ACKs'),('submitted_mbps','Mbit/s')]
    else:
        styles=[('path','auto',160,'Path, 160',AMBER,'-'),('path','pin',160,'Path, 160, A only',PURPLE,DASH),
                ('path','auto',180,'Path, 180',BLUE,DOT),('timer','pin',160,'Timer, 160, A only',TEAL,'-')]
        panels=[('even','(a)   40/40 ms'),('b60','(b)   40/60 ms')]
        measures=[('cap_kib','In-flight limit\n(KiB)'),('flight_kib','In flight\n(KiB)'),('pacing_mbps','Pacing target\n(Mbit/s)')]
    fig,axes=plt.subplots(len(measures),2,figsize=(3.37,2.30) if scheduler else (7,2.98),sharex=True,sharey='row')
    if scheduler:
        fig.subplots_adjust(left=.18,right=.978,bottom=.186,top=.76,hspace=.22,wspace=.15)
    else:
        fig.subplots_adjust(left=.165,right=.98,bottom=.134,top=.805,hspace=.17,wspace=.1)
    for j,(profile,title)in enumerate(panels):
        axes[0,j].set_title(title,pad=5,fontsize=7.8 if scheduler else 8.7)
        for i,(k,unit)in enumerate(measures):
            a=axes[i,j]
            grid(a,'y')
            a.axvspan(400,600,color='#EAF0F4',zorder=-2,lw=0)
            if j==0:
                if scheduler:a.set_ylabel(unit,labelpad=1.7,fontsize=7.3)
                else:a.set_ylabel(unit,rotation=0,ha='right',va='center',labelpad=9,fontsize=7.4)
            for arm,policy,b,legend,col,style in styles:
                b=b or lab.NATIVE[profile]
                selected=[v for v in bins if v['host']=='remote' and v['profile']==profile and v['arm']==arm
                    and v['policy']==policy and v['limit_b']==b and v[k+'_n']==v['trials']]
                assert selected
                x=[v['end_ms'] for v in selected]
                y=[v[k]for v in selected]
                if scheduler and policy in ('auto','joint'):
                    a.fill_between(x,[z[k+'_p25']for z in selected],[z[k+'_p75']for z in selected],
                                  color=col,alpha=.12,lw=0)
                a.plot(x,y,color=col,ls=style,lw=1.4 if style=='-' else 1.2)
            a.set_xlim(0,700)
            a.set_xticks(range(0,701,200 if scheduler else 100))
            if i==2:a.set_xlabel('Time from request start (ms)',fontsize=7.5)
            a.tick_params(pad=2)
    if scheduler:fig.text(.58,.02,'Time from request start (ms)',ha='center',fontsize=7.4)
    for i in range(len(measures)):
        a=axes[i,0]
        peak=a.get_ylim()[1]
        inc=next(n for n in [10,20,25,30,40,50,60,70,80,100,125,150,175,200,250,300,350,400,500,600,700,800,1000] if n*2>=peak*.93)
        a.set_yticks([0,inc,2*inc])
        a.set_ylim(0,max(peak,inc*2.07))
    fig.legend(handles=[Line2D([0],[0],ls=s,lw=1.6,color=c,label=v)for _,_,_,v,c,s in styles],
        loc='upper center',ncol=len(styles),bbox_to_anchor=(.50 if scheduler else .54,1.007),
        handlelength=1.35 if scheduler else 2.2,columnspacing=.72 if scheduler else 1.7,
        handletextpad=.42,fontsize=7.1 if scheduler else 7.4)
    save(fig,'gates' if scheduler else 'windows')

def ci(e,sim=True):
    lo,hi=('sim_lo','sim_hi') if sim else ('lo','hi')
    return '$'+f"{e['estimate']:+.2f}"+r'\, ['+f"{e[lo]:.2f},{e[hi]:.2f}"+']$'

def signed(v):
    return f'\u0024{v:+.2f}\u0024'

def publish(rows,cells,effects,bins):
    tex=rec.TEX/'auto'
    tex.mkdir(parents=True,exist_ok=True)
    curves_plot(bins,False)
    curves_plot(bins,True)
    find={(x['host'],x['profile'],x['arm'],x['policy'],x['limit_b']):x for x in cells}
    index={(e['host'],e['family'],e['contrast'],e['metric']):e for e in effects}
    def effect(f,k,h='remote',m='goodput_mbps'):return index[(h,f,k,m)]
    route=[]
    for pr,t in [('even',40),('b60',60)]:
        for b in (160,180):
            z=[t,b]
            for arm in ('path','timer'):
                for policy in ('auto','pin'):
                    v=find['remote',pr,arm,policy,b]
                    z.append(f"{v['goodput_mbps']:.2f} ({v['both_scaled_total']})")
                z.append(ci(effect('route',arm+f'_pin_{t}_{b}')))
            route.append(z)
    (tex/'route.tex').write_text(table(route,(2,)))
    loss=[]
    for title,_ in LOSS:
        label='Interaction' if title=='interaction' else '/'.join(x.capitalize() for x in title.split('/'))
        loss.append([label]+[ci(effect('loss',title,h))for h in ['guest','remote','cross']]+
                    [signed(effect('loss',title,'remote','return_bytes')['estimate'])])
    (tex/'loss.tex').write_text(table(loss,(4,6)))
    gates=[]
    for pr in ('even','ack20','b60','skew'):
        for i,p in enumerate(lab.GATES if pr in ('even','ack20') else ['joint']):
            k=pr+'_'+p
            v=find['remote',pr,'full',p,lab.NATIVE[pr]]
            gates.append([TITLES[pr] if i==0 else '',POLICY[p],f"{v['goodput_mbps']:.2f}",
                ci(effect('scheduler',k)),ci(effect('scheduler',k,'remote','return_bytes')),
                ci(effect('scheduler',k,'cross'))])
    (tex/'gates.tex').write_text(table(gates,(4,8)))
    field=[]
    for pr in ('even','b60','skew','ack20'):
        v=[find['cross',pr,'full',p,lab.NATIVE[pr]] for p in ('auto','joint')]
        q=v[0]
        field.append([TITLES[pr],f"{q['A_srtt_ms']:.0f}/{q['B_srtt_ms']:.0f}",
                      f"{q['pooled_drop_pct']:.2f}",*[f"{w['goodput_mbps']:.2f}"for w in v]])
    (tex/'field.tex').write_text(table(field))
