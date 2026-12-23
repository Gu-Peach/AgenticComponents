"""Vector result book. Run with Python containing reportlab and pypdf."""
from pathlib import Path
from io import BytesIO
import csv,sys,json,os
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor
from pypdf import PdfReader,PdfWriter,Transformation

BASE=Path(__file__).resolve().parent
D=BASE/'.work/readout' if '--partial' in sys.argv else BASE.parents[1]/'results/openplc'
FIG=BASE/'.work/preview' if '--partial' in sys.argv else D/'figures'
FONT=Path(os.environ.get('AC_FONTS','C:/Windows/Fonts'))
for code,file in [('Reg','msyh.ttc'),('Bold','msyhbd.ttc'),('Mono','consola.ttf'),('MonoB','consolab.ttf')]:
    pdfmetrics.registerFont(TTFont(code,str(FONT/file),subfontIndex=0))
W,H=1120,810
N='#1E63A6';P='#087C79';INK='#173D60';MUTE='#44637D';RULE='#C8D9E7';PAPER='#EFF6FC'
TINT='#E9F6F4';GOLD='#A55813';RED='#AF313B';WHITE='#FFFFFF'
def read(file):return json.loads((D/file).read_text('utf8'))
def csvread(file):
    with (D/file).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
S=read('summary.json');PROF=read('profiles.json');M=read('migration_manifest.json')
def total(k,b='N'):return PROF[k]['results'][0][b]

class Book:
    def __init__(self):
        self.data=BytesIO()
        self.c=canvas.Canvas(self.data,pagesize=(W,H),pageCompression=1,invariant=1)
        self.pages=0;self.figures=[]
    def label(self,x,y,txt,size=14,font='Reg',color=INK,align='left',bound=None):
        txt=str(txt)
        base=pdfmetrics.stringWidth(txt,font,size)
        if bound and base>bound:
            if base/bound>1.15:print('long:',txt,round(base),bound)
            size*=bound/base
        width=pdfmetrics.stringWidth(txt,font,size)
        if align=='center':x-=width/2
        if align=='right':x-=width
        if x<0 or x+width>W:raise ValueError((txt,x,width))
        self.c.setFont(font,size);self.c.setFillColor(HexColor(color))
        self.c.drawString(x,H-y-size*.34,txt)
    def box(self,x,y,w,h,color):
        self.c.setFillColor(HexColor(color));self.c.rect(x,H-y-h,w,h,fill=1,stroke=0)
    def line(self,x,y,w,color=RULE,h=.8):self.box(x,y,w,h,color)
    def page(self,short,title):
        if self.pages:self.c.showPage()
        self.pages+=1
        self.label(40,26,'研究点一    /    工艺执行语义验证',12,'Bold',N)
        self.label(W-40,26,'V4   /   '+short,12,'Bold',P,'right')
        self.label(40,66,title,26,'Bold',INK)
        self.line(40,90,W-80)
        self.line(40,H-43,W-80)
        self.label(40,H-23,'Agentic Components     /     OpenPLC v4.4.1     /     2026-12-22',11,'Reg',MUTE)
        self.label(W-40,H-23,'%02d    /    06'%self.pages,12,'MonoB',N,'right')
    def img(self,filename,x,y,width,height):
        self.figures.append((self.pages-1,FIG/(filename+'.pdf'),x,y,width,height))
    def table(self,y,head,rows,weights,h=30,fontsize=13,colors=None,left=None,bold=None):
        weights=[1040*z/sum(weights) for z in weights]
        for i,row in enumerate([head,*rows]):
            assert len(row)==len(weights)
            x=40
            fill=INK if i==0 else WHITE if i%2 else '#F3F7FB'
            self.box(40,y,1040,h,fill)
            for j,(v,w) in enumerate(zip(row,weights)):
                color=WHITE if i==0 else (colors or {}).get((i-1,j),INK)
                f='Bold' if i==0 or j in (bold or []) else 'Reg'
                if j in (left or []):self.label(x+9,y+h/2,v,fontsize,f,color,bound=w-17)
                else:self.label(x+w/2,y+h/2,v,fontsize,f,color,'center',bound=w-8)
                x+=w
            y+=h
            self.line(40,y,1040,'#D4E2EC',.53)
        return y
    def text(self,y,lines,size=14,color=MUTE):
        for l in lines:
            self.label(42,y,l,size,'Reg',color,bound=1036)
            y+=size*1.7
    def finish(self):
        self.c.save()
        reader=PdfReader(BytesIO(self.data.getvalue()))
        out=PdfWriter()
        for n,page in enumerate(reader.pages):
            for j,path,x,y,w,h in self.figures:
                if n!=j:continue
                img=PdfReader(str(path)).pages[0]
                iw,ih=float(img.mediabox.width),float(img.mediabox.height)
                r=min(w/iw,h/ih)
                page.merge_transformed_page(img,Transformation().scale(r).translate(x+(w-iw*r)/2,H-y-h+(h-ih*r)/2))
            out.add_page(page)
        out.add_metadata({'/Title':'工艺树生成 ST 的跨平台执行验证','/Author':'Agentic Components'})
        with (D/'V4实验结果册.pdf').open('wb') as f:out.write(f)

def generate():
    b=Book()
    rep=read('checks/replication.json') if (D/'checks/replication.json').exists() else None
    b.page('实验概览','从工艺树生成结构化文本，验证跨平台执行语义')
    vals=[('自动编译与部署',f"{S['loaded_packages']} / 12"),('主输入语义一致',f"{S['main_equal']} / 16"),
          ('合法任务双端完成',f"{S['complete_cases']} / 8"),('主输入错误交付',f"{S['incorrect_main']} 件")]
    for i,(head,v) in enumerate(vals):
        x=40+263*i
        b.box(x,109,251,75,PAPER if i<2 else TINT)
        b.label(x+18,130,head,13,'Bold',MUTE)
        b.label(x+18,161,v,23,'Bold',N if i<2 else P)
    b.text(207,[f"独立运行 {2*S['pairs']} 次，形成 {S['pairs']} 对冷启动轨迹。关闭放行的漏焊负对照单列，4 项共用前端拒绝均未生成 ST。"])
    b.img('fig2-23-architecture',40,233,1040,455)
    b.label(40,713,'图 2-23    双后端跨平台语义保持验证架构',15,'Bold',INK)
    b.text(740,['两端各自驱动全新的 Jolt 仿真副本。结果限于所测两类工艺、冻结订单与契约，无法据此推断实体设备等效或硬实时性能。'],13)
    b.page('V4a   /   变更局部性','22 项变更涉及 31 次文件修改，6 项接入双后端')
    b.label(40,119,'表 2-14    变更影响范围与后端切换',16,'Bold')
    data=csvread('ppr-groups.csv')
    group_rows=[]
    for r in data:
        plc=int(r['plc_inputs'])
        group_rows.append([r['category'],r['count'],r['plc_cases'] or 'S05-C3 仅原实验',r['devices'],'0',r['process'],r['task'],
                      '0' if plc else '未测',f"{r['old_ok']} / {4*int(r['count'])}",f"{r['paired_legal']} / {3*plc}" if plc else '未测'])
    group_rows.append(['后端切换','12 包','工作台与 OpenPLC',0,0,0,0,0,'—',f"{S['semantic_pairs']} / {S['pairs']} *"])
    head=['变更类别','项数','双端用例','设备参数','契约与适配器','工艺源码','任务书','ST 手改','既有核验','双端完成']
    b.table(143,head,group_rows,[105,52,205,83,108,80,67,70,84,94],35,13.1,left=[0,2],bold=[0])
    b.text(413,['文件列按修改次数计。标识对照只改工步名，订单变化会同时修改工艺文件中的订单头与任务书。原核验含 18 项 E4 和 4 项追加变更，每项 4 种方法。',
                '最后一列按双端都完成的配对计数。* 后端切换行统计语义一致对数，包含负对照。仅对实编译输入核对 ST 手改，首次开发成本另列。'],13)
    b.label(40,494,'同一批次中，哪些改动需要重算放行规约？',17,'Bold')
    labels={'S01-C1':'抓放工步改名','S01-C2':'订单改为一盘','S01-C3':'C4 带速降至 0.18 m/s','S08-C1':'分度工步改名','S08-C2':'订单改为两件','S08-C3':'增加 30° 中间位，90° 加工'}
    changes=csvread('variant-delta.csv')
    rows=[[r['case_id'],labels[r['case_id']],*['变化' if r[k]=='True' else '不变' for k in ['changed_tree','changed_obligations']],
           '不变' if r['identical_contracts']=='True' else '变化',r['hand_edits']] for r in changes]
    b.table(521,['用例','改动内容','控制树与任务数据','放行规约','契约文件','ST 手改'],rows,
            [117,319,184,143,140,114],29.5,13.6,left=[0,1],bold=[0])
    b.page('V4b   /   全部输入','逐例检查控制语义、独立任务符合性与错误交付')
    b.label(40,112,'表 2-15    每端三轮冷启动，交付数按每轮计',15,'Bold')
    rows=[];colors={};last=None
    for i,r in enumerate(csvread('case-summary.csv')):
        tag=r['case_id'].replace('-off','')
        rows.append([r['group'] if last!=r['group'] else '',tag+'  '+r['case'],r['deployed'],r['N'],r['P'],
                      r['semantic'],r['accepted'],r['wrong'],r['repeats']])
        last=r['group'];colors[i,0]=N
        if r['semantic']=='一致':colors[i,5]=P
        if r['case_id']=='S01-D3':
            for j in (3,4,6):colors[i,j]=GOLD
        if r['case_id']=='S08-D4-off':
            for j in (3,4,6,7):colors[i,j]=RED
    b.table(132,['组别','用例与条件','部署','N 工作台','P OpenPLC','语义','任务验收 N / P','错交 N / P','重复 N / P'],
            rows,[99,204,63,128,128,70,140,92,90],25.1,12.6,colors,left=[0,1],bold=[0])
    b.text(704,['重复列为每端 3 轮两两比较中的一致对数。交付数含已发生的错交。F2 按停稳确认评价异常处置，完整任务仍记未完成。',
        'S01-D3 停稳未确认。S01-D4 先被局部前置条件阻断。S08-D4 开启放行时在首件卸料前拒绝，关闭后两端各错交 4 件。'],12.9)
    b.page('V4b   /   机制对照','同一漏焊工艺，切换放行检查改变了实际交付')
    b.img('fig2-24-weld-release',40,102,1040,519)
    b.label(40,645,'图 2-24    漏焊的正反对照与物理后果',15,'Bold')
    b.text(678,['两组复用同一份 D4 工艺、同一份放行规约和同一 PLC 二进制。仅在冷启动时切换是否执行跨工步放行，运行中锁定。',
        '开启时，M01 在第 1,097 tick 被拒绝卸料。关闭时，同一时刻发出卸料请求，第 1,230 tick 从工装取离，第 1,529 tick 交付。',
        '负对照在第 7,920 tick 终验失败，推进最后一步后共 7,921 tick。两端各三轮，离线裁判共检出 24 件次漏焊错交。'],13.6)
    b.page('V4b   /   并行与开销','首盘双臂并行与 OpenPLC 运行测量')
    b.img('fig2-25-sort-cost',49,96,1022,650)
    b.label(40,751,'图 2-25    同一输入两端各自独立驱动物理世界，先汇合再发盘。通信往返时间包含等待周期任务的时间。',12.2,'Bold',MUTE)

    b.page('V4b   /   计时与复核','扫描时长、通信往返与整步耗时分别统计')
    stages=[[key,m['inputs'],m['runs'],m['pairs'],f"{m['ticks_P']:,}",f"{m['scans']:,}"] for key,m in S['stages'].items()]
    stages.append(['合计',S['valid_profiles'],S['pairs']*2,S['semantic_pairs'],f"{S['ticks']:,}",f"{S['scans']:,}"])
    b.table(111,['阶段','动态配置','独立运行','语义一致对数','P 端逻辑 tick','实际任务扫描'],stages,[108,149,154,188,208,200],32,14,bold=[0])
    b.label(40,303,'按原始样本合并的墙钟时间',17,'Bold')
    rows=[[title,f"{n:,}",*[f"{S[k][col]:,.3f}" for col in ('min','mean','median','p95','max')]]
       for k,title,n in [('scan_us','周期任务扫描 / µs',S['scans']),('frame_rtt_ms','Modbus 往返 / ms',S['frames']),('step_ms','含物理推进整步 / ms',S['ticks'])]]
    b.table(328,['指标','样本数','最小值','均值','中位数','P95','最大值'],rows,[226,137,122,122,122,122,145],33,13.5,left=[0],bold=[0])
    b.text(489,[f"设定周期 5 ms。已执行扫描超过周期 {S['scan_exceeds_period']} 次。另有 {S['runs_with_skips']} 轮出现调度告警，从 {S['dispatch_gaps']} 处计划时间间隔复算出 {S['overruns']} 个跳过周期。",
        f"总确认帧 {S['frames']:,}，其中 {S['cleanup_frames']} 帧用于物理停止后的控制器清理。断线、错帧及读超时合计 {S['runtime_errors']} 次。运行环境为普通 WSL，未启用实时调度。"],13.4)
    b.label(40,565,'测量边界与复核入口',17,'Bold')
    notes=[('执行边界','S01 原任务的 40 个结构化条件根在 ST 中求值。S08 的 12 个原生条件拆为物理观测与 PLC 判断。'),
           ('计时边界','整步包含观测编码、通信、设备控制与物理推进。最大值出现在 S01 双臂首次提交时，同帧通信耗时仅 3.386 ms。'),
           ('验证范围','覆盖两类工艺和一个外部软 PLC 后端，主要构造为 seq、par、repeat、invoke。未检验硬件 PLC 或实时生产节拍。'),
           ('计时复验',f"改在停机后写盘，追加 51 次 PLC 复验。调度计数器共记录 {rep['native_skip_counter']} 个跳过周期。{rep['identical_trace']} 组复验的控制与物理轨迹均与主批次一致。" if rep else '独立计时复验详见实测报告。')]
    for j,(k,txt) in enumerate(notes):
        y=605+j*40
        b.label(42,y,k,14,'Bold',N);b.label(147,y,txt,13.4,'Reg',INK,bound=923)
    b.finish()
if __name__=='__main__':generate()
