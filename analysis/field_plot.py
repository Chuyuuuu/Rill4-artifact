"""Sender-local trajectories from the two-site transfers. Every point uses complete rounds."""
import numpy as np
from charts import plt,grid,save,Line2D,AMBER,TEAL,GREY,BLUE,INK
import records as rec
from factor_results import DT,NAMES

STYLES={'Path':(AMBER,'-'),'Timer':(BLUE,(0,(4,1.5))),
        'Full':(GREY,'-'),'Joint':(TEAL,(0,(4,1.5)))}
PANELS=[
    ('a','+40/40','even',160,'route',[('Path','path','pin'),('Timer','timer','pin')]),
    ('b','+40/60','b60',160,'route',[('Path','path','pin'),('Timer','timer','pin')]),
    ('c','+40/40','even',160,'scheduler',[('Full','full','auto'),('Joint','full','joint')]),
    ('d','Return 20','ack20',280,'scheduler',[('Full','full','auto'),('Joint','full','joint')])]
METRICS=[('cap_kib','In-flight limit\n(KiB)'),('pacing_mbps','Pacing target\n(Mbit/s)'),
         ('submitted_mbps','UDP writes\n(Mbit/s)')]

def field_curves(samples,effects):
    assert 100%DT==0
    span=100//DT
    summary=[]
    for panel,_,pr,limit,family,arms in PANELS:
        match={e['rounds']for e in effects if e['host']=='cross' and e['family']==family and e['metric']=='goodput_mbps'}
        rounds,=match
        blocks=list(map(int,rounds.split()))
        assert len(blocks)>=2
        for name,arm,policy in arms:
            key=('cross',pr,arm,policy,limit)
            subset=[samples[key,b]for b in blocks]
            for stop in range(100,1201,100):
                last=stop//DT
                if not all(len(ticks)>=last for ticks,_ in subset):break
                assert all(ticks[last-1]==stop for ticks,_ in subset)
                row=dict(panel=panel,profile=pr,arm=arm,policy=policy,limit_b=limit,
                         label=name,end_ms=stop,n=len(blocks),rounds=rounds)
                for metric,_ in METRICS:
                    j=NAMES.index(metric)
                    # 先对每条轨迹的五个相邻速率区间求平均，再取跨轮中位数。
                    if metric=='submitted_mbps':
                        x=[trace[last-span:last,j].mean() for _,trace in subset]
                    else:x=[trace[last-1,j] for _,trace in subset]
                    row[metric+'_n']=int(np.isfinite(x).sum())
                    q=np.quantile(x,[.25,.5,.75]) if np.isfinite(x).all() else [None]*3
                    row[metric+'_p25'],row[metric],row[metric+'_p75']=q
                summary.append(row)
    return summary

def publish(samples,effects):
    curves=field_curves(samples,effects)
    rec.write_csv('site-sender.csv',curves)
    plot(curves)

def plot(curves):
    fig,axes=plt.subplots(2,2,figsize=(3.37,2.30),sharex=True,sharey='row')
    fig.subplots_adjust(left=.173,right=.96,bottom=.186,top=.76,hspace=.22,wspace=.15)
    for col,(panel,label,_,_,_,arms)in enumerate(PANELS[2:]):
        axes[0,col].set_title('('+'ab'[col]+')  '+label,pad=5,fontsize=7.8)
        for i,(metric,axis)in enumerate(METRICS[1:]):
            a=axes[i,col]
            grid(a,'y')
            if col==0:a.set_ylabel(['Pacing','UDP'][i],labelpad=1.7,fontsize=7.3)
            for name,_,_ in arms:
                v=[r for r in curves if r['panel']==panel and r['label']==name and r[metric] is not None]
                assert len(v)>=2
                x=[r['end_ms']for r in v]
                color,style=STYLES[name]
                a.fill_between(x,[r[metric+'_p25']for r in v],[r[metric+'_p75']for r in v],
                               color=color,alpha=.13,lw=0)
                a.plot(x,[r[metric]for r in v],ls=style,color=color,lw=1.25)
            a.set_xlim(0,1210)
            a.set_xticks([0,400,800,1200])
            a.tick_params(pad=2,labelsize=7)
    for i in range(2):
        a=axes[i,0]
        top=a.get_ylim()[1]
        step=next(q for q in [5,10,15,20,25,30,40,50,60,75,100,125,150,200,250,300,400,500,600,750,1000,1250,1500,2000,3000,5000,7500,10000] if 2*q>=top*.95)
        a.set_yticks([0,step,2*step])
        a.set_ylim(0,max(top,2.08*step))
    fig.text(.57,.02,'Time from first large send (ms)',color=INK,ha='center',fontsize=7.4)
    fig.legend(handles=[Line2D([0],[0],ls=ls,color=c,lw=1.4,label=n) for n,(c,ls)in STYLES.items() if n in ('Full','Joint')],
               loc='upper center',ncol=2,bbox_to_anchor=(.555,1.007),handlelength=2.25,columnspacing=2.0)
    save(fig,'field')
