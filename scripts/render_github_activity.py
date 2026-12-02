"""Render the profile's activity charts using only GitHub's public data."""
import argparse
from collections import Counter
from datetime import date, timedelta
from html import escape, unescape
from html.parser import HTMLParser
import json
import math
import re
from pathlib import Path
from urllib.request import Request, urlopen

OWNER = 'Cipherweave'

class Calendar(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.dates, self.counts, self.tip = {}, {}, None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'td' and 'ContributionCalendar-day' in a.get('class', ''):
            self.dates[a['id']] = date.fromisoformat(a['data-date'])
        if tag == 'tool-tip':
            self.tip = a.get('for')

    def handle_endtag(self, tag):
        if tag == 'tool-tip':
            self.tip = None

    def handle_data(self, data):
        m = re.match(r'\s*(No|[0-9,]+) contributions?\b', unescape(data), re.I)
        if self.tip and m:
            count = m[1].replace(',', '')
            self.counts[self.tip] = int(count) if count.isdigit() else 0

    def series(self):
        if len(self.dates) < 350 or not self.dates.keys() <= self.counts.keys():
            raise ValueError('GitHub contribution calendar is incomplete')
        return sorted((d, self.counts[k]) for k, d in self.dates.items())

def request(url, token='', api=False):
    headers = {'User-Agent':'Cipherweave-Profile-Dashboard'}
    if api:
        headers['Accept'] = 'application/vnd.github+json'
        if token:
            headers['Authorization'] = 'Bearer ' + token
    with urlopen(Request(url, headers=headers), timeout=30) as f:
        return f.read().decode()

def get_data(token):
    api = 'https://api.github.com'
    today = date.today()
    html = request(f'https://github.com/users/{OWNER}/contributions')
    repos = []
    for page in range(1, 11):
        batch = json.loads(request(f'{api}/users/{OWNER}/repos?per_page=100&page={page}', token, True))
        if not isinstance(batch,list):
            raise ValueError('Unexpected repository response')
        repos.extend(batch)
        if len(batch) < 100:
            break
    else:
        raise ValueError('Repository pagination limit reached')
    return html, repos

LIGHT = dict(panel='#ffffff', header='#f6f8fa', line='#d0d7de', ink='#1f2328', mute='#59636e', grid='#d8dee4', accent='#18766e', levels=['#eff2f5','#b4d8ce','#7bb8aa','#3a9083','#18766e'], palette=['#18766e','#8250df','#0969da','#9a6700','#bf3989','#59636e'])
DARK = dict(panel='#0d1117', header='#151b23', line='#30363d', ink='#f0f6fc', mute='#9198a1', grid='#30363d', accent='#65c2b0', levels=['#212830','#224940','#327468','#49a390','#79d6c2'], palette=['#65c2b0','#ab7df8','#58a6ff','#e3b341','#f778ba','#9198a1'])

def streaks(days):
    result = []
    for day, count in days:
        if count <= 0:
            continue
        if result and (day-result[-1][1]).days == 1:
            result[-1] = (result[-1][0],day)
        else:
            result.append((day,day))
    return result

def span(a,b):
    short = lambda d: f'{d:%b} {d.day}'
    return short(a) if a==b else f'{short(a)} – {short(b)}'

BENCHMARK_URL = 'https://cavalryterminal.com/benchmark'
BENCHMARK_PUBLISHED = [('GPT 6.1',40.8,95.8),('Claude Opus 5.5',67.5,90.0)]

def benchmark():
    try:
        html = request(BENCHMARK_URL)
        match = re.search(r'<div class="bench-bars-row"[^>]*aria-label="([^"]+)"',html)
        if match:
            rows = [(name,float(web),float(cav)) for name,web,cav in re.findall(
                r'([^:.][^:]{0,35}): (\d+(?:\.\d+)?)% with web search only, (\d+(?:\.\d+)?)% with Cavalry',
                unescape(match[1]))]
            if len(rows)==2 and all(0<=web<=100 and 0<=cav<=100 for _,web,cav in rows):
                return [(name.strip(' .'),web,cav) for name,web,cav in rows]
    except OSError:
        pass
    print('Benchmark: using last verified published result.')
    return BENCHMARK_PUBLISHED

def draw(days, repos, colors, mobile, scores):
    c = colors
    W, H = (400, 1246) if mobile else (820, 665)
    split = 446
    top = 263
    panels = ([(0,0,W,218),(0,218,W,224),(0,442,W,204),(0,646,W,200),(0,846,W,200),(0,1046,W,200)]
              if mobile else [(0,0,split,top),(split,0,W-split,top),
                              (0,top,split,465-top),(split,top,W-split,465-top),
                              (0,465,split,200),(split,465,W-split,200)])
    end = max(d for d,_ in days)
    counts = dict(days)
    start = end - timedelta(days=363)
    total = sum(n for d,n in days if d >= start)
    langs = Counter(r.get('language') or 'Unclassified' for r in repos if not r['fork'])
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W*2}" height="{H*2}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="title desc">',
           '<title id="title">GitHub activity</title>',
           f'<desc id="desc">{total:,} profile contributions in 52 weeks. {sum(langs.values())} original public repositories.</desc>',
           f'<style>text{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;fill:{c["ink"]};font-variant-numeric:tabular-nums}}.muted{{fill:{c["mute"]}}}</style>']

    def add(s): out.append(s)
    def rect(x,y,ww,hh,fill,rx=0,stroke=None):
        add(f'<rect x="{x:g}" y="{y:g}" width="{ww:g}" height="{hh:g}" rx="{rx}" fill="{fill}"'+(f' stroke="{stroke}"' if stroke else '')+'/>')
    def label(x,y,s,sz=12,wt=400,muted=False,anchor='start'):
        add(f'<text x="{x:g}" y="{y:g}" font-size="{sz}" font-weight="{wt}" text-anchor="{anchor}"'+(' class="muted"' if muted else '')+f'>{escape(str(s))}</text>')
    def line(x1,y1,x2,y2,color):
        add(f'<path d="M{x1:g} {y1:g}H{x2:g}" stroke="{color}"/>' if y1==y2 else f'<path d="M{x1:g} {y1:g}L{x2:g} {y2:g}" stroke="{color}"/>')
    def panel(i,title,meta):
        x,y,w,h=panels[i]
        add(f'<g transform="translate({x} {y})">')
        rect(0,0,w,33,c['header'])
        line(0,33.5,w,33.5,c['line'])
        label(14,21,title,14,650)
        label(w-14,21,meta,10,550,True,'end')
        return w,h

    rect(0,0,W,H,c['panel'])
    w,h = panel(0,'Contribution trend','52 WEEKS')
    label(14,73,f'{total:,}',29,660)

    weeks = [sum(counts.get(start+timedelta(days=7*i+j),0) for j in range(7)) for i in range(52)]
    step = max(1, math.ceil(max(weeks)/4/25)*25) if max(weeks)>40 else max(1,math.ceil(max(weeks)/4))
    top = step*4
    chart_x, chart_r, chart_y, base = 46, w-16, 94, h-32
    for i in range(5):
        yy=base-(base-chart_y)*i/4
        line(chart_x,yy,chart_r,yy,c['grid'])
        label(chart_x-7,yy+3,f'{i*step:,}',9,450,True,'end')
    pts=[(chart_x+(chart_r-chart_x)*i/51,base-(base-chart_y)*n/top) for i,n in enumerate(weeks)]
    trace=' L'.join(f'{x:.2f} {y:.2f}' for x,y in pts)
    add(f'<path d="M{chart_x} {base} L{trace} L{chart_r} {base} Z" fill="{c["accent"]}" fill-opacity=".09"/>')
    add(f'<path d="M{trace}" fill="none" stroke="{c["accent"]}" stroke-width="1.9" stroke-linejoin="round" stroke-linecap="round"/>')
    for i in (0,13,26,39,51):
        label(pts[i][0],h-18,(start+timedelta(weeks=i)).strftime('%b'),10,500,True,'middle')
    add('</g>')

    w,h = panel(1,'Contribution calendar','26 WEEKS')
    sunday=end-timedelta(days=(end.weekday()+1)%7 + 25*7)
    cells=[(sunday+timedelta(days=7*i+j),i,j) for i in range(26) for j in range(7)]
    active=sum(bool(counts.get(day)) for day,_,_ in cells if day<=end)
    label(14,73,str(active),29,660)
    label(14,91,'Active days',11,500,True)
    dx = (w-50)/26
    dy = 11.5 if mobile else 15
    for j,name in ((1,'M'),(3,'W'),(5,'F')):
        label(14,123+j*dy,name,9,550,True)
    for day,i,j in cells:
        if day>end: continue
        n=counts.get(day,0)
        level=0 if not n else 1 if n<5 else 2 if n<15 else 3 if n<50 else 4
        x,y=34+i*dx,114+j*dy
        rect(x,y,dx-2,dy-2.4,c['levels'][level],1.5)
        if j==0 and (i==0 or 1<=day.day<=7) and (i<23 or day.day<=3):
            label(x,108,day.strftime('%b'),10,500,True)

    label(w-108,h-15,'0',10,500,True,'end')
    for i,col in enumerate(c['levels']):
        rect(w-102+i*12,h-24,9,9,col,1.5)
    label(w-14,h-15,'50+',10,500,True,'end')
    add('</g>')

    w,h = panel(3,'Contribution streaks','52 WEEKS')
    runs = streaks([(d,n) for d,n in days if d >= start])
    duration = lambda run: (run[1]-run[0]).days + 1
    rows=sorted(runs,key=lambda run:(duration(run),run[1]),reverse=True)[:4]
    best=duration(rows[0]) if rows else 0
    current=duration(runs[-1]) if runs and (end-runs[-1][1]).days<=1 else 0
    label(14,73,f'{best} days',26,660)
    label(14,90,'Longest streak',10,500,True)
    label(w-14,73,f'{current} days',24,660,False,'end')
    label(w-14,90,'Current streak',10,500,True,'end')
    for i,run in enumerate(rows):
        y=115+i*19
        n=duration(run)
        label(14,y,span(*run),10,500)
        rect(130,y-8,w-172,6,c['grid'],2)
        rect(130,y-8,(w-172)*n/best,6,c['accent'],2)
        label(w-14,y,n,11,600,False,'end')
    add('</g>')

    w,h = panel(2,'Repository languages','PUBLIC REPOS')
    entries=sorted(langs.items(),key=lambda a:(-a[1],a[0]))
    if len(entries)>5:
        entries=entries[:5]+[('Other',sum(n for _,n in entries[5:]))]
    n_repo=sum(langs.values())
    center_x, center_y, radius = 78,121,49
    circumference=2*math.pi*radius
    add(f'<circle cx="{center_x}" cy="{center_y}" r="{radius}" fill="none" stroke="{c["grid"]}" stroke-width="12"/>')
    offset=0
    for i,(lang,n) in enumerate(entries):
        length=n/n_repo*circumference
        visible=min(circumference,max(0,length-(1.8 if len(entries)>1 else 0)))
        col=c['palette'][i]
        add(f'<circle cx="{center_x}" cy="{center_y}" r="{radius}" fill="none" stroke="{col}" stroke-width="12" stroke-dasharray="{visible:.2f} {circumference-visible:.2f}" stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 {center_x} {center_y})"/>')
        offset+=length
        y=121+(i-(len(entries)-1)/2)*19
        add(f'<circle cx="163" cy="{y-4:g}" r="3.5" fill="{col}"/>')
        label(175,y,lang,12,500)
        label(w-15,y,n,12,600,False,'end')
    label(center_x,125,n_repo,26,660,False,'middle')
    label(center_x,143,'repos',11,500,True,'middle')

    add('</g>')

    w,h = panel(4,'Active days by weekday','52 WEEKS')
    day_names=('Mon','Tue','Wed','Thu','Fri','Sat','Sun')
    day_counts=Counter(d.weekday() for d,n in days if d>=start and n>0)
    left,right,baseline=29,w-19,160
    peak=52
    for mark in (0,13,26,39,52):
        yy=baseline-mark*1.89
        line(left,yy,right,yy,c['grid'])
        label(left-5,yy+3,mark,9,500,True,'end')
    interval=(right-left)/7
    for i,name in enumerate(day_names):
        x=left+(i+.5)*interval
        n=day_counts[i]
        yy=baseline-n*1.89
        rect(x-10,yy,20,n*1.89,c['accent'],2)
        label(x,yy-6,n,10,650,False,'middle')
        label(x,181,name,10,500,True,'middle')
    add('</g>')

    w,h = panel(5,'Cavalry research benchmark','ACCURACY')
    rect(14,48,8,8,c['palette'][2],1)
    label(27,56,'Web search only',10,550,True)
    rect(121,48,8,8,c['accent'],1)
    label(134,56,'With Cavalry',10,550,True)
    for i,(name,web,cav) in enumerate(scores):
        y=81+i*59
        label(14,y,name,11,650)
        room=w-68
        for j,(v,col) in enumerate(((web,c['palette'][2]),(cav,c['accent']))):
            yy=y+8+j*15
            rect(14,yy,room,7,c['grid'],2)
            rect(14,yy,room*v/100,7,col,2)
            label(w-14,yy+7,f'{v:.1f}%',10,600,False,'end')
    add('</g>')
    if mobile:
        for y in (218,442,646,846,1046):
            line(0,y+.5,W,y+.5,c['line'])
    else:
        line(split+.5,0,split+.5,H,c['line'])
        line(0,top+.5,W,top+.5,c['line'])
        line(0,465.5,W,465.5,c['line'])

    add('</svg>')
    return '\n'.join(out)+'\n'

def main():
    import os
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,default=Path('resources/activity'))
    args=p.parse_args()
    html,repos=get_data(os.getenv('GH_TOKEN',''))
    days=Calendar(html).series()
    args.out.mkdir(parents=True,exist_ok=True)
    scores=benchmark()
    for theme,colors in [('light',LIGHT),('dark',DARK)]:
        for size in ('wide','compact'):
            (args.out/f'{theme}-{size}.svg').write_text(draw(days,repos,colors,size=='compact',scores),encoding='utf-8')
    print(f'Generated 4 variants through {days[-1][0]}.')

if __name__=='__main__':
    main()
