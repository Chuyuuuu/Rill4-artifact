"""Final figure. All rates and shares are receiver measurements."""
import numpy as np
import charts as ch
from matplotlib import pyplot as plt

ARMS=[('full','Full',ch.BLUE,'o'),('piggy','Piggy',ch.AMBER,'s'),('cap','Piggy+Omit',ch.TEAL,'^')]

def publish(rows,cells,effects):
    figured={(x['series'],x['profile'],x['arm']):x for x in cells}
    fig=plt.figure(figsize=(7,146/72))
    def axes(x,y,w,h):return fig.add_axes([x/504,y/146,w/504,h/146])
    def label(x,y,name,sz=8,bold=False,align='left',color=ch.INK):
        fig.text(x/504,y/146,name,ha=align,va='center',fontsize=sz,color=color,
                 fontweight='bold' if bold else 'normal')
    for left,profile,title,ticks in [(25,'even','(a) 40/40 ms',[40,42,44,46]),
                                     (161,'far','(b) 230/230 ms',[32,36,40,44])]:
        ax=axes(left,37,112,87)
        ax.set(xlim=(.68,4.32),ylim=(ticks[0]-.35,ticks[-1]+.8),yticks=ticks,
               xticks=[1,2,3,4],xticklabels=['8','16','24','32'])
        ch.grid(ax,'y')
        label(left-12,138,title,8.6,True)
        label(left+109,138,'Mbit/s',7.4,False,'right',ch.GREY)
        ax.axvline(2,color=ch.GREY,lw=.65,ls=(0,(3,2)))
        for k,(arm,name,color,marker) in enumerate(ARMS):
            v=figured['long',profile,arm]
            assert v['n']>0
            values=[v[f'Q{j}_mbps_median'] for j in range(1,5)]
            assert all(ax.get_ylim()[0]<y<ax.get_ylim()[1] for y in values)
            ax.plot(np.arange(1,5)+.088*(k-1),values,marker=marker,lw=1.15,ms=4.3,
                    markeredgecolor='white',markeredgewidth=.42,color=color,label=name)
        if profile=='even':
            fig.legend(*ax.get_legend_handles_labels(),loc='lower left',ncol=3,fontsize=7.6,
                       bbox_to_anchor=(.036,-.017),handlelength=1.5,columnspacing=2,handletextpad=.45)
    label(148,18,'End of each 8 MiB interval (MiB)',7.6,False,'center')
    label(288,138,'(c) One incumbent CUBIC flow',8.6,True)
    ax=axes(349,29,121,88)
    ax.set(ylim=(-.5,4.5),xlim=(0,100),xticks=[0,25,50,75,100],yticks=[])
    ch.grid(ax)
    ax.axvline(50,color=ch.GREY,lw=.8,ls=(0,(3,2)))
    label(288,125,'Entrant',7.35,True)
    label(483,125,'Jain',7.35,True,'center')
    for j,(arm,name,color,_) in enumerate(ARMS+[('budget','Budget',ch.TEAL,'D'),('tcp','CUBIC',ch.GREY,'D')]):
        x=[r['incumbent_pct'] for r in rows if r['series']=='share' and r['arm']==arm and r['ok']]
        c=figured['share','common',arm]
        assert len(x)==c['n'] and all(0<=v<=100 for v in x)
        # 每个小点都是一次传输。轻微纵向偏移只为区分相近的观测值。
        ax.scatter(x,4-j+np.linspace(-.18,.18,len(x)),s=11,facecolor=color,edgecolor='none',alpha=.52)
        ax.plot(np.median(x),4-j,marker='|',ms=10,mew=1.85,color=ch.INK)
        y=29+(4.5-j)*88/5
        label(288,y,name,7.7)
        label(483,y,f"{c['jain_median']:.3f}",7.45,False,'center')
    label(409,6,"Incumbent share (%)",7.6,False,'center')
    ch.save(fig,'rates')
