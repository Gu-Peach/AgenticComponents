"""Three publication figures. SVG text is editable. PDF embeds TrueType subsets."""
from pathlib import Path
import os,sys,csv,json,math,re,gzip,struct
BASE=Path(__file__).resolve().parent
W=BASE/'.work'
os.environ.setdefault('MPLCONFIGDIR',str(W/'mpl-cache'))
import numpy as np
import matplotlib as mpl
mpl.use('Agg')
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.font_manager import FontProperties
from matplotlib.patches import FancyBboxPatch, Rectangle,FancyArrowPatch,Polygon,Circle
mpl.rcParams.update({'pdf.fonttype':42,'svg.fonttype':'none','axes.unicode_minus':False,
                     'svg.hashsalt':'ac-v4-publication','path.simplify':False})
N='#1E63A6';P='#087C79';INK='#173D60';SOFT='#466680';NAVY='#0F4375';FAINT='#E7EFF6'
BL='#EFF6FD';GR='#EAF7F5';WHITE='#FFFFFF';RED='#B92C32';OR='#B5580F';GOLD='#F7C673'
FONT=Path(os.environ.get('AC_FONTS','C:/Windows/Fonts'))
def font(sz,bold=False,code=False):
    p=FONT/(('consolab.ttf' if bold else 'consola.ttf') if code else ('msyhbd.ttc' if bold else 'msyh.ttc'))
    return FontProperties(fname=str(p),size=sz*.72,weight='bold' if bold else 'normal')

class Sheet:
    def __init__(self,w,h):
        self.w,self.h=w,h
        self.fig=Figure(figsize=(w/100,h/100),dpi=100,facecolor=WHITE)
        FigureCanvasAgg(self.fig)
        self.ax=self.fig.add_axes([0,0,1,1],xlim=(0,w),ylim=(h,0))
        self.ax.axis('off')
        self.texts=[]
    def label(self,x,y,s,size=20,color=INK,bold=False,align='center',mono=False,maxw=None,**kw):
        a=self.ax.text(x,y,str(s),color=color,fontproperties=font(size,bold,mono),ha=align,va='center',
                      linespacing=1.32,zorder=9,**kw)
        self.texts.append((a,maxw))
        return a
    def rect(self,x,y,w,h,fill=WHITE,edge='none',radius=0,lw=1.6,**kw):
        opts=dict(facecolor=fill,edgecolor=edge,linewidth=lw,**kw)
        p=FancyBboxPatch((x,y),w,h,boxstyle=f'round,pad=0,rounding_size={radius}',**opts) if radius else Rectangle((x,y),w,h,**opts)
        return self.ax.add_patch(p)
    def line(self,x1,y1,x2,y2,c=FAINT,lw=1.4,dash=False,**kw):
        return self.ax.plot([x1,x2],[y1,y2],color=c,lw=lw,ls=(0,(4,3)) if dash else '-',solid_capstyle='round',**kw)
    def arrow(self,x1,y1,x2,y2,c=N,both=False,lw=2,**kw):
        return self.ax.add_patch(FancyArrowPatch((x1,y1),(x2,y2),arrowstyle='<|-|>' if both else '-|>',
                  mutation_scale=15,lw=lw,shrinkA=0,shrinkB=0,color=c,**kw))
    def dot(self,x,y,r,c,edge=WHITE,lw=1.5):
        return self.ax.add_patch(Circle((x,y),r,fc=c,ec=edge,lw=lw,zorder=7))
    def title(self,x,y,t,color=N,size=26):
        self.rect(x,y-13,6,26,color,radius=2)
        self.label(x+18,y,t,size,INK,True,'left')
    def save(self,dest,stem,caption):
        dest.mkdir(exist_ok=True,parents=True)
        self.fig.canvas.draw()
        renderer=self.fig.canvas.get_renderer()
        for txt,width in self.texts:
            bbox=txt.get_window_extent(renderer)
            if width and bbox.width>width:
                print('Width',stem,txt.get_text(),round(bbox.width,1),'>',width)
            if bbox.x0<0 or bbox.x1>self.w or bbox.y0<0 or bbox.y1>self.h:raise ValueError(txt.get_text())
        for ext in ('svg','pdf'):
            metadata={'Title':caption,'Creator':'Agentic Components / test1'}
            if ext=='pdf':metadata.update(CreationDate=None,ModDate=None)
            else:metadata.update(Date=None)
            self.fig.savefig(dest/(stem+'.'+ext),format=ext,metadata=metadata)
        self.fig.savefig(W/(stem+'.png'),format='png',dpi=80)
        print(stem,self.w,self.h)

def architecture(dest):
    s=Sheet(1660,722)
    L,R,A=s.label,s.rect,s.arrow
    s.title(26,34,'冻结输入与编译')
    s.title(374,34,'两套独立的控制与物理闭环')
    s.title(1336,34,'离线核验')
    R(26,80,284,207,BL,'#B1CCE6',12)
    L(168,111,'同一组场景模型',23,NAVY,True)
    for k,(txt,sub) in enumerate([('工艺程序','process.py'),('契约与参数','contract.json'),('验收任务书','task-spec.json')]):
        y=156+48*k
        if k:s.line(48,y-24,287,y-24,'#CDE0F2')
        L(47,y,txt,18,INK,False,'left')
        L(292,y,sub,16,SOFT,False,'right',True)
    R(26,355,284,217,WHITE,'#99BFE6',12)
    L(168,389,'共用前端',24,NAVY,True)
    L(168,430,'语法、参数与行为绑定校验',18,SOFT)
    R(46,461,244,44,BL,radius=6)
    L(168,483,'控制树 IR 与资源表',20,N,True)
    R(46,513,244,41,BL,radius=6)
    L(168,533,'obligations.json',20,N,True,mono=True)
    A(168,288,168,353)
    L(181,322,'同一订单',17,SOFT,False,'left')
    s.line(311,485,342,485,N,2)
    s.line(342,188,342,485,N,2)
    A(342,188,376,188)
    A(342,469,376,469)
    s.dot(342,469,5,N,N,0)
    def panel(x,y,w,h,color,fill,border,letter,title,right):
        R(x,y,w,h,fill,border,13)
        R(x+22,y+17,35,33,color,radius=7)
        L(x+39.5,y+33,letter,23,WHITE,True,mono=True)
        L(x+70,y+34,title,23,color,True,'left')
        L(x+w-22,y+34,right,18,SOFT,False,'right')
    panel(378,80,892,225,N,BL,'#B6D2EB','N','工作台原生端','独立冷启动 · 物理步长 1/60 s')
    panel(378,345,892,254,P,GR,'#9ECFCA','P','外部软 PLC 端','独立冷启动 · 物理步长 1/60 s')
    def card(x,y,w,t1,t2,edge,color,ts=21):
        R(x,y,w,88,WHITE,edge,8)
        L(x+w/2,y+28,t1,ts,color,True,maxw=w-8)
        L(x+w/2,y+61,t2,18,SOFT,maxw=w-8)
    card(403,147,292,'工作台调度器 M','契约判定与放行检查','#94BBE3',NAVY)
    card(1013,147,232,'Jolt 仿真副本 A','设备行为与物理反馈','#94BBE3',NAVY)
    A(701,175,1006,175,N)
    A(1006,212,701,212,N)
    L(854,156,'动作请求与撤销',17,NAVY)
    L(854,235,'信号、观测与回执',17,NAVY)
    L(824,272,'保留原生调度与请求关联，按共享放行规约检查前置工序',19,SOFT)
    card(400,424,172,'ST 自动生成','工艺树与规约','#8ECAC5',P,20)
    card(621,424,190,'OpenPLC v4','周期任务 5 ms','#8ECAC5',P)
    card(859,424,188,'Modbus TCP','帧号与双缓冲','#8ECAC5',P)
    card(1095,424,153,'Jolt 副本 B','驱动与测量','#8ECAC5',P,20)
    A(574,468,617,468,P)
    A(813,468,855,468,P,True)
    A(1049,468,1091,468,P,True)
    L(824,548,'PLC 执行工步编排、身份核对、资源仲裁与跨工步放行',20,P,True)
    L(824,578,'设备适配器映射观测与回执，收到整帧确认后才推进物理仿真',18,SOFT)
    R(1336,80,300,519,WHITE,'#AAC7E1',12)
    L(1486,116,'轨迹与物理回执',23,NAVY,True)
    L(1486,155,'按订单、工件和激活号对齐',18,SOFT)
    s.line(1358,188,1613,188,'#B8CFE4')
    for i,(h,sub) in enumerate([('跨端控制语义','偏序、参数、身份与互斥'),('独立任务符合性','逐件交付、加工凭证与末态'),('错误预防与处置','拒绝层次、错交与停稳确认')]):
        y=212+i*123
        R(1356,y,260,100,'#F2F6FB',radius=8)
        L(1486,y+30,h,21,NAVY,True)
        L(1486,y+68,sub,18,SOFT,maxw=250)
    A(1272,188,1333,188,N)
    A(1272,469,1333,469,P)
    # Independent route directly from the original task sheet.
    s.line(26,252,9,252,SOFT,1.6,True)
    s.line(9,252,9,657,SOFT,1.6,True)
    s.line(9,657,1485,657,SOFT,1.6,True)
    A(1485,657,1485,601,SOFT,False,1.7,linestyle='--')
    R(419,628,675,57,WHITE,zorder=4)
    L(758,655,'独立裁判读取原任务书与补充验收条件，直接核验两端的原始证据',22,INK,True)
    s.save(dest,'fig2-23-architecture','工艺树双后端编译、闭环执行与独立验收')

def read(folder):
    data={}
    for b in 'NP':
        with (folder/f'trace_events_{b}.jsonl').open(encoding='utf8') as stream:
            for line in stream:
                row=json.loads(line)
                if row['rep']==1:data.setdefault((row['case_id'],b),[]).append(row)
    return data
def rows(data,key,b,ev):return [r for r in data[key,b] if r['event']==ev]
def intervals(data,key,b):
    complete={r['request']:r['tick'] for r in rows(data,key,b,'complete')}
    return [(r['tick'],complete[r['request']],r)for r in rows(data,key,b,'submit') if r['request'] in complete]


def timeline(folder,dest):
    data=read(folder)
    s=Sheet(1620,804)
    L,R=s.label,s.rect
    on='S08-D4';off=on+'-off'
    start=200;edge=1565
    colors=['#286AA6','#527FA7','#147F83','#E9A95C']
    labels=['人员上料','分度至 180°','回转至 0°','卸料']
    def axes(name,k,x,y):
        L(40,y,'工作台' if k=='N' else 'OpenPLC',21,INK,True,'left')
        R(146,y-15,31,30,N if k=='N' else P,radius=5)
        L(162,y,k,20,WHITE,True,mono=True)
    def tag(x,y,color,text):
        R(x,y-9,22,17,color,radius=3);L(x+32,y,text,18,SOFT,False,'left')
    s.title(28,35,'放行开启  /  首件卸料前拦截',N)
    L(edge,34,'S08-D4    同一份缺少焊接工步的工艺树',21,SOFT,False,'right')
    gate=rows(data,on,'P','guard_reject')[0]
    cut=gate['tick']
    sx=lambda t:start+910*t/cut
    points=intervals(data,on,'N')
    assert len(points)==3
    y1=131;y2=205
    for x in (0,*[p[1] for p in points],cut):
        if x!=cut and abs(x-cut)<40:continue
        s.line(sx(x),91,sx(x),253,'#D1DEE9',1)
        L(sx(x),276,f'{x:,}',20,SOFT,False,mono=True)
    for b,y in zip('NP',[y1,y2]):
        axes(on,b,start,y)
        for i,(a,e,r) in enumerate(intervals(data,on,b)):
            R(sx(a),y-22,sx(e)-sx(a)-1,44,colors[i],radius=3)
            L((sx(a)+sx(e))/2,y,labels[i],20,WHITE,True)
        x=sx(rows(data,on,b,'guard_reject')[0]['tick'])
        s.dot(x,y,9,RED)
    s.line(sx(cut),87,sx(cut),252,RED,2.7)
    L(sx(cut)-8,74,'首件卸料提交前',18,RED,True,'right')
    L((start+sx(cut))/2,310,'首件局部时间轴  /  逻辑 tick',18,SOFT)
    R(1150,87,415,159,'#FFF3F1','#F1C8C4',9)
    L(1175,122,'缺少 welding 加工凭证',23,RED,True,'left')
    L(1175,168,f'第 {cut:,} tick 拒绝首件卸料',21,INK,False,'left')
    L(1175,208,'M01 留在 T1 工装上，0 件错交',21,INK,False,'left')
    s.line(26,342,1592,342,'#AEC8DB',1.5)
    s.title(28,384,'放行关闭  /  四件漏焊后交付',OR)
    for x,c,t in zip([610,766,952,1133],colors,labels):tag(x,384,c,t)
    def take(x,y):
        s.ax.add_patch(Polygon([(x,y-8),(x+7,y),(x,y+8),(x-7,y)],fc=WHITE,ec=INK,lw=1.3,zorder=6))
    take(1292,384); L(1308,384,'从工装取离',18,SOFT,False,'left')
    end=next(x['tick'] for x in rows(data,off,'P','state') if x['status']=='failed')
    sx=lambda t:start+(edge-start)*t/8000
    top=512;bottom=594
    for tick in range(0,8001,1000):
        x=sx(tick);s.line(x,465,x,644,'#D7E4EF',1)
        L(x,667,f'{tick:,}',19,SOFT,False,mono=True)
    deliveries=rows(data,off,'N','delivery')
    assert len(deliveries)==4 and all(d['incorrect'] for d in deliveries)
    for i,d in enumerate(deliveries):
        x=sx(d['tick'])
        L(x,443,d['subject_id']+' 错交',20,OR,True)
        L(x,471,format(d['tick'],','),19,OR,True,mono=True)
        s.line(x,488,x,625,OR,1.25,True,zorder=3)
    for b,y in zip('NP',(top,bottom)):
        axes(off,b,start,y)
        s.line(start,y,sx(end),y,'#97ADBD',1.4)
        calls=intervals(data,off,b)
        assert len(calls)==16
        for i,(a,e,r) in enumerate(calls):
            R(sx(a),y-17,sx(e)-sx(a)-1,34,colors[i%4],radius=1,zorder=4)
        for d in rows(data,off,b,'take_from_fixture'):take(sx(d['tick']),y)
        for d in rows(data,off,b,'delivery'):
            x=sx(d['tick'])
            s.dot(x,y,8,OR)
        x=sx(end)
        s.line(x-7,y-7,x+7,y+7,RED,3,zorder=5);s.line(x-7,y+7,x+7,y-7,RED,3,zorder=5)
    last=sx(deliveries[-1]['tick'])
    L((last+sx(end))/2,553,'等待终验',18,SOFT)
    L(sx(end),441,'终验失败',20,RED,True,'right')
    L(sx(end),470,format(end,','),19,RED,True,'right',True)
    L((start+edge)/2,705,'整单时间轴  /  逻辑 tick',18,SOFT)
    R(27,738,1565,51,'#F3F7FA',radius=7)
    L(810,763,'两图各取第 1 轮。上图放大首件卸料前的过程，下图显示整单。离线裁判依据物理交付与焊接回执核验每件工件。',19,INK)
    s.save(dest,'fig2-24-weld-release','S08 漏焊时开启与关闭放行的双后端时间轴')


def gantt(folder,dest):
    data=read(folder)
    s=Sheet(1700,1110)
    L,R=s.label,s.rect
    key='S01-O'
    first_exit=next(x for x in rows(data,key,'P','submit') if x['device']=='C2' and x['target']=='C2.exit')
    join=rows(data,key,'P','join')[0]['tick']
    both={b:[(r['tick'],r['end_tick']) for r in rows(data,key,b,'overlap') if r['tick']<join] for b in 'NP'}
    assert both['P']==both['N']
    total=sum(b-a for a,b in both['P'])
    s.title(24,34,'(a)  S01 首盘设备活动与并行汇合')
    for x,t,c in [(789,'N  工作台',N),(961,'P  OpenPLC',P)]:
        R(x,24,30,18,c,radius=2)
        L(x+41,33,t,20,SOFT,False,'left')
    R(1180,22,36,23,'#FCEED3','#D29638',2,1.1,linestyle='--')
    L(1228,34,'双臂同时忙碌的实测区间',20,SOFT,False,'left')
    xmin,xmax=119,1315
    sx=lambda t:xmin+(xmax-xmin)*t/15000
    for x in (0,3000,6000,9000,12000,15000):
        s.line(sx(x),92,sx(x),450,'#CFDDEA',1)
        L(sx(x),478,f'{x:,}',19,SOFT,mono=True)
    for a,b in both['P']:
        R(sx(a),157,sx(b)-sx(a),221,'#FEF5E4','#D39D3C',2,1.05,linestyle=(0,(4,3)),zorder=.7)
    for i,dev in enumerate(['C2','R1','C4','R2','C3']):
        y=125+i*72
        L(43,y,dev,25,INK,True,mono=True)
        s.line(xmin,y+33,xmax,y+33,'#D8E2E9',.8)
        for b,delta,c in [('N',-11,N),('P',11,P)]:
            L(90,y+delta,b,16,c,True,mono=True)
            for a,end,r in intervals(data,key,b):
                if r['device']!=dev or a>=15000 or end>15000:continue
                R(sx(a),y+delta-8,max(.7,sx(end)-sx(a)-.65),16,c,radius=1,zorder=4)
        if dev=='C2':
            L(sx(1310),y,'进盘到位',17,SOFT,False,'left')
            L(sx(14350),y,'空盘出线',17,SOFT,False,'right')
    s.line(sx(join),88,sx(join),447,'#8D5216',1.9,True,zorder=5)
    L(sx(join),72,'汇合',17,'#8D5216',True)
    L((xmin+xmax)/2,510,'逻辑 tick  /  色条为请求提交至控制器确认完成',18,SOFT)
    R(1356,87,321,364,BL,'#B6CDE2',10)
    L(1382,121,'首盘双臂重叠',20,NAVY,True,'left')
    L(1382,168,f'{total:,} tick',32,NAVY,True,'left',True)
    s.line(1381,201,1649,201,'#ACC9E2')
    ends=[]
    for dev in ['C4','C3']:
        ends.append(max(y for a,y,r in intervals(data,key,'P') if r['device']==dev and y<join))
    for i,(t,v) in enumerate(zip(['R1 与 C4 完成','R2 与 C3 完成','PLC 双支汇合','C2 发盘请求'],[*ends,join,first_exit['tick']])):
        y=236+i*51
        L(1382,y,t,19,INK,i>1,'left')
        L(1648,y,format(v,','),21,INK if i<2 else P,True,'right',True)
    s.line(24,538,1676,538,'#BDD1E3')
    s.title(24,574,'(b)  OpenPLC 扫描、通信往返与生成规模',P)
    L(1665,574,'三轮合并    圆点为均值，上端横线为最大值',20,SOFT,False,'right')
    records=list(csv.DictReader(open(folder/'plc_runtime_metrics.csv',encoding='utf-8-sig')))
    labels=['S01-'+k for k in ['O','C1','C2','C3','D3','D4','F1','F2']]+['S08-'+k for k in ['O','C1','C2','C3','D3','D4','D4-off','F1','F2']]
    info={}
    for key in labels:
        rr=[r for r in records if r['case_id']==key]
        if not rr:continue
        assert len(rr)==3
        info[key]={}
        for metric,count,scale in [('scan_us','scans',.001),('RTT_ms','frames',1)]:
            m=sum(float(r[metric+'_mean'])*int(r[count]) for r in rr)/sum(int(r[count]) for r in rr)
            mmax=max(float(r[metric+'_max']) for r in rr)
            info[key][metric]=[m*scale,mmax*scale]
    high=max(v['RTT_ms'][1] for v in info.values())
    hi=50 if high<40 else 100 if high<90 else 250
    def sy(y):return 915-255*math.log(y/.005)/math.log(hi/.005)
    x0,xmax=194,1666
    dx=(xmax-x0)/17
    for y,t in [(.01,'0.01'),(.05,'0.05'),(.2,'0.2'),(1,'1'),(5,'5'),(20,'20')]+([(100,'100')] if hi>=100 else []):
        s.line(x0,sy(y),xmax,sy(y),'#B35820' if y==5 else '#D8E2EC',1.3 if y==5 else .9,y==5)
        L(x0-18,sy(y),t,18,SOFT,False,'right',True)
    L(29,664,'耗时 / ms',19,INK,True,'left')
    L(29,692,'对数坐标',17,SOFT,False,'left')
    L(29,sy(5),'扫描周期',17,'#A25314',True,'left')
    for x,c,t in [(206,P,'任务扫描耗时'),(509,N,'Modbus 帧往返耗时（含等待扫描）')]:
        s.dot(x,624,7,c,c,.6);L(x+16,624,t,19,c,True,'left')
    L(1665,624,'5 ms 虚线仅对应扫描周期',18,'#A25314',False,'right')
    for i,(sid,wid) in enumerate([('S01',8),('S08',9)]):
        x=x0+(8 if i else 0)*dx
        R(x+2,1014,dx*wid-4,38,BL if not i else GR,radius=4)
        L(x+dx*wid/2,1033,sid+'   '+('双臂分拣' if not i else '分度焊接'),19,N if not i else P,True)
    R(x0,957,xmax-x0,51,'#F5F8FB',radius=4,zorder=.3)
    s.line(x0+8*dx,651,x0+8*dx,1008,'#BCCEDB')
    L(x0-16,935,'输入条件',18,INK,True,'right')
    L(x0-16,982,'ST 行数 / POU',18,INK,True,'right')
    for i,k in enumerate(labels):
        x=x0+(i+.5)*dx
        name=k.split('-',1)[-1]
        if k=='S08-D4-off':name='D4关'
        if k=='S08-D4':name='D4开'
        L(x,935,name,18,INK,True)
        if k not in info:continue
        for m,xp,c in [('scan_us',x-12,P),('RTT_ms',x+12,N)]:
            mean,peak=info[k][m]
            s.line(xp,sy(mean),xp,sy(peak),c,1.8)
            s.line(xp-6,sy(peak),xp+6,sy(peak),c,1.9)
            s.dot(xp,sy(mean),5.1,c,c,.8)
        package=re.sub('-F[12]$','-O',k.replace('-off',''))
        path=W/'packs'/package/'program.st'
        if not path.exists():path=folder/'programs'/package/'program.st'
        code=path.read_text(encoding='utf-8')
        n=len(re.findall(r'^(?:PROGRAM|FUNCTION|FUNCTION_BLOCK)\s+',code,re.M))
        L(x,983,f'{len(code.splitlines())}/{n}',18,NAVY,True,mono=True)
    lost=sum(int(record['overruns']) for record in records)
    L(854,1082,f'主批次记录到 {lost} 个未调度周期。耗时统计仅含实际执行的扫描。D4 开、关复用同一程序，F1、F2 复用原任务程序。',18,SOFT)
    s.save(dest,'fig2-25-sort-cost','双臂并行分拣、汇合发盘与 OpenPLC 扫描和通信开销')
if __name__=='__main__':
    folder=W/'readout' if '--partial' in sys.argv else BASE.parents[1]/'results/openplc'
    dest=W/'preview' if '--partial' in sys.argv else folder/'figures'
    architecture(dest);timeline(folder,dest);gantt(folder,dest)
