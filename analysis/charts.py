"""Vector figures, sized directly for a 7 inch text block."""
import os
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt
from matplotlib.ticker import FuncFormatter,MaxNLocator
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
import numpy as np
from records import TEX
from outcomes import DISPLAY,ORDER

INK='#163447'
TEAL='#006C73'
AMBER='#A74920'
BLUE='#315B9B'
GREY='#637682'
LIGHT='#DCE4E8'
PALE='#F1F5F6'
plt.rcParams.update({
    'font.family':'DejaVu Sans','font.size':8.0,'axes.titlesize':8.7,'axes.titleweight':'bold',
    'axes.titlepad':8,'axes.labelsize':8.0,'axes.labelpad':4,'axes.linewidth':.6,'axes.spines.top':False,
    'axes.spines.right':False,'axes.spines.left':False,'axes.spines.bottom':False,
    'axes.edgecolor':INK,'axes.labelcolor':INK,'text.color':INK,'axes.titlecolor':INK,
    'xtick.color':GREY,'ytick.color':INK,'xtick.labelsize':7.5,'ytick.labelsize':7.5,
    'xtick.major.size':0,'ytick.major.size':0,'legend.fontsize':7.4,'legend.frameon':False,
    'lines.linewidth':1.25,'pdf.fonttype':42,'ps.fonttype':42,'pdf.compression':9,
    'figure.facecolor':'white','savefig.facecolor':'white','axes.facecolor':'white',
})
def save(fig,name):
    dest=TEX/'figures'
    dest.mkdir(exist_ok=True,parents=True)
    fig.savefig(dest/(name+'.pdf'),metadata={'Creator':'Matplotlib','CreationDate':None,'ModDate':None})
    plt.close(fig)
def grid(ax,axis='x'):
    ax.set_axisbelow(True)
    ax.grid(axis=axis,color=LIGHT,lw=.55)

def architecture():
    """Schematic cross-lane recovery. Packet numbers illustrate one possible trace."""
    fig=plt.figure(figsize=(7,247/72))
    ax=fig.add_axes([0,0,1,1])
    ax.set(xlim=(0,504),ylim=(-86,161))
    ax.set_axis_off()

    def label(x,y,txt,size=8,col=INK,bold=False,ha='left'):
        ax.text(x,y,txt,va='center',ha=ha,fontsize=size,color=col,
                fontweight='bold' if bold else 'normal')
    def line(x,y,u,v,col,width=.9):
        ax.plot([x,u],[y,v],lw=width,color=col,solid_capstyle='butt')
    def arrow(x,y,u,v,col):
        ax.annotate('',xy=(u,v),xytext=(x,y),arrowprops=dict(
            arrowstyle='-|>',color=col,lw=1.15,mutation_scale=9,shrinkA=0,shrinkB=0))

    for x,stop,title in [(1,145,'Sender'),(162,342,'QUIC connections'),(359,503,'Receiver')]:
        label(x,153,title,8.9,bold=True)
        line(x,143,stop,143,INK,1)
    # 发送与反馈分占上下两行，箭头方向表示数据流，不表示时序或用时。
    for x,y,heading,first,second,tint,col in [
        (1,81,'Session repair buffer','Keep one copy of symbol 73','Select a lane for each attempt','#EDF3FA',BLUE),
        (359,81,'Stream reassembly','Filter duplicate symbol IDs','Deliver bytes in offset order','#EDF3FA',BLUE),
        (1,3,'Sender feedback','Either ACK can stop retries','Lane ACKs also drive pacing','#EAF5F3',TEAL),
        (359,3,'Shared ACK scheduler','Track packets and symbols','Pack pending reports together','#EAF5F3',TEAL)]:
        ax.add_patch(Rectangle((x,y),144,54,facecolor=tint,edgecolor='none'))
        line(x+1,y,x+1,y+54,col,1.8)
        label(x+9,y+42,heading,8.25,col,True)
        label(x+9,y+26,first,7.85)
        label(x+9,y+12,second,7.85)
    arrow(73,57,73,81,TEAL)
    label(81,69,'Release once',7.4,TEAL)
    arrow(431,81,431,57,TEAL)
    label(439,69,'Receipt',7.4,TEAL)
    label(162,128,'IPv4',7.9,BLUE,True)
    label(190,128,'Packet 41',7.9)
    label(240,128,'Symbol 73',7.9)
    line(145,118,299,118,BLUE,1.25)
    for dy in [-4,4]:
        line(298,118-dy,306,118+dy,AMBER,1.5)
    label(312,118,'Lost',7.9,AMBER,True)
    label(162,100,'IPv6',7.9,BLUE,True)
    label(190,100,'Packet 18',7.9)
    label(240,100,'Symbol 73',7.9)
    label(298,100,'Retry',7.9,BLUE,True)
    arrow(145,90,359,90,BLUE)
    # 同一条记录内包含两种报告。只画一条回程箭头。
    label(252,64,'One feedback record',8.1,TEAL,True,'center')
    ax.add_patch(Rectangle((162,25),180,28,facecolor='white',edgecolor=TEAL,lw=.8))
    line(252,25,252,53,TEAL,.7)
    label(207,44,'PathAck',7.9,TEAL,True,'center')
    label(207,33,'IPv6 packet 18',7.4,INK,False,'center')
    label(297,44,'SymAck',7.9,TEAL,True,'center')
    label(297,33,'Covers symbol 73',7.4,INK,False,'center')
    arrow(359,15,145,15,TEAL)
    # 控制器按顺序处理同一份通道反馈。下排为本次处理返回时使用的速率。
    line(1,-6,503,-6,INK,1)
    label(1,-16,'One sender update per affected address family',8.5,INK,True)
    cells=[(1,108,'Short overload?','Reset to delivery',AMBER),
           (138,242,'Startup loss exit?','Use loss estimate',AMBER),
           (272,374,'Round still open?','Keep eligible credit',BLUE),
           (404,503,'Round boundary','Drain, hold or probe',TEAL)]
    for i,(x,x1,question,action,col) in enumerate(cells):
        mid=(x+x1)/2
        ax.add_patch(Rectangle((x,-45),x1-x,19,fc=PALE,ec=LIGHT,lw=.65))
        label(mid,-35.5,question,7.8,INK,True,'center')
        arrow(mid,-45,mid,-62,col)
        if i<3:
            label(mid+4,-52,'yes',7.2,col)
            u=cells[i+1][0]
            arrow(x1+1,-36,u-1,-36,GREY)
            label((x1+u)/2,-29,'no',7.2,GREY,False,'center')
        label(mid,-72,action,7.55,col,True,'center')
        line(x,-82,x1,-82,col,.9)
    save(fig,'architecture')

def example():
    """Two protocol examples. Times are schematic, never loaded as observations."""
    fig,(a,b)=plt.subplots(1,2,figsize=(7,1.78),gridspec_kw={'width_ratios':[1.05,1]})
    fig.subplots_adjust(left=.008,right=.991,bottom=.01,top=.815,wspace=.096)
    for ax in (a,b):
        ax.axis('off')
        ax.set_xlim(0,100)
        ax.set_ylim(0,100)
    a.set_title('(a) One scheduler, two deadlines',loc='left')
    b.set_title('(b) One record, two processing orders',loc='left')
    x=lambda ms:24+ms*10.1
    for t in [0,1,2,3,4,5,6,7]:
        a.plot([x(t),x(t)],[19,81],lw=.56,color=LIGHT)
        a.text(x(t),10,t,ha='center',va='center',fontsize=7.1,color=GREY)
    a.text(0,10,'Time (ms)',color=GREY,va='center',fontsize=7.1)
    for name,y,dirty in [('Lane A',72,0),('Lane B',46,1)]:
        a.text(0,y,name,va='center',fontweight='bold',fontsize=7.6)
        a.plot([x(dirty),x(dirty+6)],[y,y],color=BLUE,lw=1.1,linestyle=(0,(2,2)))
        a.plot([x(dirty),x(2)],[y,y],color=TEAL,lw=2.2)
        a.plot(x(dirty),y,'o',ms=4.3,color=TEAL)
        a.plot(x(dirty+6),y,'o',ms=4,mfc='white',mec=BLUE)
    a.vlines(x(2),27,83,color=TEAL,lw=1)
    a.vlines(x(6),27,79,color=BLUE,lw=1,linestyle=(0,(2,2)))
    a.text(x(2),92,'Session due',ha='center',color=TEAL,fontsize=7.2,fontweight='bold')
    a.text(x(6),92,'A due',ha='center',color=BLUE,fontsize=7.2,fontweight='bold')
    a.annotate('',xy=(x(2),27),xytext=(x(6),27),
               arrowprops=dict(arrowstyle='<->',linewidth=.75,color=INK,shrinkA=0,shrinkB=0))
    a.text(x(4),32,'4 ms',ha='center',fontsize=7)
    b.add_patch(Rectangle((0,70),98,28,facecolor=PALE,lw=0))
    for x,w,col,msg in [(0,49,TEAL,'Session    1, 3, 4'),(49,49,BLUE,'Lanes    1, 3, 4')]:
        b.plot([x,x+w],[98,98],lw=1.8,color=col,solid_capstyle='butt')
        b.text(x+w/2,84,msg,ha='center',va='center',fontsize=7.9,color=col,fontweight='bold')
    for x,s,align in [(1,'First handler','left'),(58,'Session credit','center'),(86,'Lane credit','center')]:
        b.text(x,55,s,va='center',ha=align,color=GREY,fontsize=7.25)
    for y in [44,23,2]:b.plot([0,98],[y,y],lw=.62,color=LIGHT)
    for y,text,v in [(33.5,'Session',3),(12.5,'Lane',0)]:
        b.text(1,y,text,va='center',fontsize=7.8)
        for x,num,col in [(58,v,TEAL),(86,3-v,BLUE)]:
            b.text(x,y,str(num),ha='center',va='center',color=col if num else GREY,
                  fontweight='bold'if num else 'normal',fontsize=8.6)
    save(fig,'example')
def rows(ax,labels,left=True):
    y=np.arange(len(labels))
    ax.set_ylim(len(labels)-.5,-.5)
    ax.set_yticks(y,labels if left else [])
    grid(ax)
    return y

def forest(ax,values,color=TEAL,style='o',offset=0,adjusted=False,marker=3.8):
    e=np.array([v['effect'] for v in values])
    prefix='adjusted_'if adjusted else ''
    lo=np.array([v[prefix+'low']for v in values])
    hi=np.array([v[prefix+'high']for v in values])
    y=np.arange(len(e))+offset
    ax.hlines(y,lo,hi,color=color,lw=1.12,zorder=2)
    ax.vlines(np.r_[lo,hi],np.tile(y,2)-.08,np.tile(y,2)+.08,color=color,lw=.82,zorder=2)
    ax.plot(e,y,style,color=color,ms=marker,mec='white',mew=.48,zorder=3)
    return lo.min(),hi.max()

def overlap(summary,effects):
    labels=[DISPLAY[k]for k in ORDER]
    fig,axes=plt.subplots(1,3,figsize=(7,3.18),gridspec_kw={'width_ratios':[1.05,1.05,1.4]})
    fig.subplots_adjust(left=.172,right=.977,bottom=.173,top=.876,wspace=.23)
    for i,ax in enumerate(axes):
        y=rows(ax,labels,i==0)
        for j in (1.5,9.5):ax.axhline(j,color=LIGHT,lw=.75)
    a,b,c=axes
    a.set_title('(a) First handler',loc='left')
    b.set_title('(b) Outside record',loc='left')
    c.set_title('(c) Full vs. Path',loc='left')
    raw=np.array([1000*summary[k]['retired']/summary[k]['sources']for k in ORDER])
    candidate=np.array([summary[k]['net_candidates_per_k']for k in ORDER])
    a.barh(y,raw,height=.50,color=BLUE,zorder=2)
    b.barh(y,candidate,height=.50,color=AMBER,zorder=2)
    for ax,v in ((a,raw),(b,candidate)):
        ax.set_xlim(0,max(v)*1.25)
        ax.xaxis.set_major_locator(MaxNLocator(4,steps=[1,2,2.5,5,10]))
        ax.set_xlabel('Per 1,000 symbols')
        for i,x in enumerate(v):
            s=f'{x:.0f}' if ax==a else f'{x:.2f}'
            ax.text(x+max(v)*.023,i,s,va='center',fontsize=6.8)
    c.axvline(0,color=INK,lw=.8)
    lo,hi=forest(c,[effects[k]for k in ORDER],adjusted=True)
    extent=max(5,1.1*max(-lo,hi))
    lim=np.ceil(extent/2)*2
    c.set_xlim(-lim,lim)
    c.xaxis.set_major_locator(MaxNLocator(5,symmetric=True))
    c.set_xlabel('Goodput change (%)')
    save(fig,'overlap')

def rates(delays,idx):
    """Absolute rates from both hosts and the pooled remote forward drop fraction."""
    fig,axes=plt.subplots(1,3,figsize=(7,2.26))
    fig.subplots_adjust(left=.073,right=.992,top=.836,bottom=.402,wspace=.197)
    xp=np.arange(len(delays))
    arms=[('path','Path',BLUE,'s',-.19),('timer','Timer',TEAL,'o',0),
          ('full','Full',AMBER,'^',.19)]
    for i,(ax,key,title) in enumerate(zip(axes,['timing','timingrep','timing'],
            ['(a) Remote (Mbit/s)','(b) Guest (Mbit/s)','(c) Remote drops (%)'])):
        ax.set_title(title,loc='left',fontsize=8.15,pad=6)
        ax.set_xlim(-.55,len(delays)-.45)
        ax.set_ylim((33,43) if i<2 else (0,11))
        ax.set_yticks([34,36,38,40,42] if i<2 else [0,2,4,6,8,10])
        ax.set_xticks([])
        grid(ax,'y')
        coord=ax.get_xaxis_transform()
        for x in xp[:-1]:ax.axvline(x+.5,color=PALE,lw=.65,zorder=0)
        if i==0:
            ax.text(-.74,-.145,'B (ms)',ha='right',va='center',transform=coord,
                    color=INK,fontsize=7.2,fontweight='bold')
        for x,d in enumerate(delays.values()):
            ax.text(x,-.145,str(d),ha='center',va='center',transform=coord,
                    color=INK,fontsize=7.3,fontweight='bold')
        ax.plot([-.55,len(delays)-.45],[-.23,-.23],lw=.75,color=LIGHT,transform=coord,clip_on=False)
        for j,(arm,label,color,marker,offset) in enumerate(arms):
            rows=[idx[key,p,arm] for p in delays]
            if i<2:
                lo,mid,hi=[np.array([c[k+'_mbps'] for c in rows]) for k in ('q25','median','q75')]
                assert np.all((33<=lo)&(lo<=mid)&(mid<=hi)&(hi<=43))
                ax.vlines(xp+offset,lo,hi,lw=1.25,color=color,zorder=2)
                for values in (lo,hi):
                    ax.hlines(values,xp+offset-.057,xp+offset+.057,lw=.85,color=color,zorder=2)
            else:
                mid=[100*c['fwd_dropped']/c['fwd_attempted'] for c in rows]
                offset*=.55
                ax.plot(xp+offset,mid,lw=.95,color=color)
            ax.plot(xp+offset,mid,marker,ms=4.45,mew=.5,mec='white',color=color,zorder=3)
            row_y=-.345-j*.196
            if i==0:
                ax.plot([-.86],[row_y],marker,ms=4,color=color,transform=coord,clip_on=False)
                ax.text(-1.04,row_y,label,ha='right',va='center',color=color,
                        fontsize=7.2,transform=coord,fontweight='bold')
            for x,v in enumerate(mid):
                ax.text(x,row_y,f'{v:.2f}',ha='center',va='center',color=INK,fontsize=7.0,transform=coord)
    save(fig,'timing')
