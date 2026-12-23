"""Render the thesis plots from closed-loop trial data, without a simulation or network."""
from __future__ import annotations
import json
import sys
from html import escape
from pathlib import Path

RESULTS = Path(__file__).resolve().parents[1] / 'results'
FIG = RESULTS / 'figures'
WB = RESULTS / 'workbench'
PLC = RESULTS / 'openplc'
NAVY, BLUE, GREEN = '#084F87', '#2375AF', '#006D66'
TEXT, DIM, GRID, W = '#112F48', '#48627A', '#D4E2ED', '#FFFFFF'
AMBER, RED = '#A54516', '#B13430'


def data(file):
    return json.loads(file.read_text(encoding='utf-8-sig'))


def fmt(value):
    return f'{value:,}'.replace(',', '\u202f')


class SVG:
    def __init__(self, title, height):
        self.doc = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1800" height="{height}" '
                    f'viewBox="0 0 1800 {height}" role="img" '
                    'font-family="Microsoft YaHei, Noto Sans CJK SC, SimHei, sans-serif">',
                    f'<title>{escape(title)}</title>']
        self.rect(0, 0, 1800, height, W)

    def rect(self, x, y, w, h, color, radius=0, style=''):
        self.doc.append(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" '
                        f'rx="{radius}" fill="{color}" {style}/>')

    def label(self, x, y, v, color=TEXT, size=33, bold=False, anchor='middle'):
        self.doc.append(f'<text x="{x:g}" y="{y+size*.36:g}" fill="{color}" font-size="{size}" '
                        f'font-weight="{700 if bold else 400}" text-anchor="{anchor}">{escape(str(v))}</text>')

    def line(self, x1, y1, x2, y2, color=GRID, w=2, dash=False):
        a='stroke-dasharray="11 8"' if dash else ''
        self.doc.append(f'<line x1="{x1:g}" y1="{y1:g}" x2="{x2:g}" y2="{y2:g}" stroke="{color}" stroke-width="{w}" {a}/>')

    def dot(self, x, y, color, radius=10):
        self.doc.append(f'<circle cx="{x:g}" cy="{y:g}" r="{radius}" fill="{color}" stroke="white" stroke-width="3"/>')

    def band(self, y, text, color=NAVY):
        self.rect(14,y,1772,70,color,6)
        self.label(900,y+35,text,W,39,True)

    def output(self):
        return ('\n'.join(self.doc+['</svg>'])+'\n').encode('utf-8')


def platform():
    events={}
    for bk in ('N','P'):
        with (PLC/f'trace_events_{bk}.jsonl').open(encoding='utf8')as f:
            for line in f:
                e=json.loads(line)
                if e['rep']==1:
                    events.setdefault((bk,e['case_id'],e['event']),[]).append(e)
    s=SVG('工作台与 OpenPLC 的首盘分拣和首件漏焊控制记录',1280)
    s.band(10,'（a） S01 首盘双臂作业与空盘出线')
    for x,k,c in [(68,'N  工作台',BLUE),(442,'P  OpenPLC',GREEN),(842,'R1、R2 同时忙碌','#F7D99E')]:
        s.rect(x,110,53,24,c,3)
        s.label(x+73,122,k,TEXT,31,False,'start')
    left,right=140,1320
    x=lambda t:left+(right-left)*t/15000
    joins=events['P','S01-O','join']
    join=joins[0]['tick']
    overlap={}
    spans={}
    exits={}
    for b in 'NP':
        which=lambda label:events[b,'S01-O',label]
        overlap[b]=[(e['tick'],e['end_tick']) for e in which('overlap') if e['tick']<join]
        end={e['request']:e['tick'] for e in which('complete')}
        spans[b]=[(e['device'],e['tick'],end[e['request']]) for e in which('submit') if end[e['request']]<=15000]
        exits[b]=next(e['tick']for e in which('submit') if e['device']=='C2' and e['target']=='C2.exit')
    assert spans['N']==spans['P'] and overlap['N']==overlap['P']
    assert join<exits['N']==exits['P']
    for start,end in overlap['N']:
        s.rect(x(start),236,x(end)-x(start),239,'#FCECCB')
    for t in range(0,15001,3000):
        s.line(x(t),158,x(t),562)
        s.label(x(t),595,fmt(t),DIM,28)
    for i,dev in enumerate(['C2','R1','C4','R2','C3']):
        y=196+i*81
        s.label(48,y,dev,TEXT,33,True)
        s.line(left,y+39,right,y+39)
        for b,offset,c in [('N',-15,BLUE),('P',15,GREEN)]:
            s.label(107,y+offset,b,c,24,True)
            for d,t,u in spans[b]:
                if dev==d:s.rect(x(t),y+offset-11,max(1,x(u)-x(t)),22,c,2)
    s.line(x(join),155,x(join),557,AMBER,3,True)
    s.label(x(join)-21,194,'汇合后发盘',AMBER,29,True,'end')
    s.label(724,644,'仿真步',DIM,29)
    s.rect(1360,164,425,429,'#F0F6FA',10)
    s.label(1572,210,'首盘双臂重叠',NAVY,33,True)
    s.label(1572,271,fmt(sum(u-t for t,u in overlap['P']))+' 步',NAVY,42,True)
    s.line(1393,314,1752,314,'#ADC6D8')
    ends=[max(u for d,t,u in spans['P'] if d==k)for k in ('C4','C3')]
    assert max(ends)<join
    for j,(k,t) in enumerate(zip(['R1、C4 完成','R2、C3 完成','PLC 汇合','C2 发盘'],[*ends,join,exits['P']])):
        s.label(1394,358+j*62,k,TEXT,29,False,'start')
        s.label(1752,358+j*62,fmt(t),GREEN if j>1 else TEXT,31,True,'end')
    s.band(695,'（b） S08 漏焊时首件 M01 的卸料判定',GREEN)
    left,right=289,1747
    x=lambda t:left+(right-left)*t/1600
    for i,(color,label) in enumerate([(BLUE,'上料'),('#577D9C','分度至 180°'),(GREEN,'回转至 0°'),('#EBAB55','卸料')]):
        pos=[292,558,971,1340][i]
        s.rect(pos,803,49,23,color,3)
        s.label(pos+71,815,label,TEXT,30,False,'start')
    for t in (0,400,800,1200,1600):
        s.line(x(t),857,x(t),1176)
        s.label(x(t),1205,fmt(t),DIM,27)
    for n,(key,title) in enumerate([('S08-D4','开启放行'),('S08-D4-off','关闭放行')]):
        first=904+171*n
        s.label(102,first+24,title,GREEN if n==0 else AMBER,33,True)
        for index,b in enumerate('NP'):
            y=first+51*index
            s.label(234,y,b,BLUE if b=='N' else GREEN,31,True)
            end={e['request']:e['tick']for e in events[b,key,'complete']}
            cmds=[e for e in events[b,key,'submit']if e['subject_id']=='M01']
            assert len(cmds)==3+n
            for c,e in zip([BLUE,'#577D9C',GREEN,'#EBAB55'],cmds):
                s.rect(x(e['tick']),y-17,x(end[e['request']])-x(e['tick'])-1,34,c,3)
            if n==0:
                deny=events[b,key,'guard_reject'][0]['tick']
                s.dot(x(deny),y,RED)
            else:
                delivered=events[b,key,'delivery'][0]
                assert delivered['incorrect']
                s.dot(x(delivered['tick']),y,AMBER)
        if n==0:
            s.line(x(deny),873,x(deny),986,RED,4)
            s.label(x(deny)+29,903,fmt(deny)+' 步拒绝卸料',RED,31,True,'start')
            s.label(x(deny)+29,955,'工件留在转台',DIM,29,False,'start')
        else:
            s.line(x(delivered['tick']),1042,x(delivered['tick']),1157,AMBER,3,True)
            s.label(x(delivered['tick']),1017,fmt(delivered['tick'])+' 步首次错交',AMBER,30,True,'end')
    s.label(1010,1250,'仿真步',DIM,29)
    return s.output()


def pallet():
    cases=data(WB/'case-evidence.json')['S05-D4']
    info=next(x for x in data(WB/'summary.json')['primary'] if x['scene']=='S05' and x['case']=='D4' and x['method']=='M0')
    plain,guard=cases['M0'],cases['M']
    attempt=plain['release_requests'][0]
    departed=plain['delivery_ticks'][0]
    stop=info['first_tick']
    assert attempt==guard['gate_tick'] and guard['retained'] and not guard['release_requests']
    assert attempt<departed<stop and info['bad_units']==len(plain['bad_materials'])
    s=SVG('S05 删除加工工步后的发盘决策与交付结果',538)
    x=lambda t:203+1470*(t-22500)/3000
    for t in range(22500,25501,500):
        s.line(x(t),85,x(t),419,GRID,2)
        s.label(x(t),454,fmt(t),DIM,31)
    s.label(940,509,'仿真步',DIM,30)
    for y,k,c,until in [(163,'M0',NAVY,stop),(342,'M',GREEN,attempt)]:
        s.label(88,y,k,c,43,True)
        s.line(x(22500),y,x(until),y,c,6)
    s.line(x(attempt),65,x(attempt),410,DIM,3,True)
    s.dot(x(attempt),163,BLUE,12)
    s.dot(x(departed),163,AMBER,13)
    s.rect(x(stop)-11,152,22,22,TEXT,2)
    s.dot(x(attempt),342,GREEN,13)
    s.label(x(attempt),39,fmt(attempt)+' 步',TEXT,35,True)
    s.label(x(attempt),213,'提交发盘请求',NAVY,32,True)
    s.label(x(departed),107,fmt(departed)+' 步整盘离场',AMBER,32,True)
    s.label(x(stop),107,fmt(stop)+' 步终验失败',TEXT,32,True)
    s.label((x(departed)+x(stop))/2,216,str(info['bad_units'])+' 件未经加工的工件已经交付',AMBER,33,False)
    s.label(x(attempt)+40,342,'拒绝发盘，9 件工件均留在原槽',GREEN,36,True,'start')
    return s.output()


def build(check=False):
    assets={'图2-17-双臂并行与漏焊放行的双端对照.svg':platform(),
            '图2-18-漏加工时的发盘决策与交付结果.svg':pallet()}
    for name,body in assets.items():
        if check:
            if (FIG/name).read_bytes()!=body:raise ValueError('Figure data changed: '+name)
        else:
            (FIG/name).write_bytes(body)
    print('Verified data for 2 figures' if check else 'Rendered 2 SVGs from measured results')


if __name__=='__main__':
    build('--check' in sys.argv)
