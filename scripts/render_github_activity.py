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
from urllib.parse import urlencode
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
    query = urlencode({'q': f'author:{OWNER} author-date:{today - timedelta(days=364)}..{today} is:public','per_page':100})
    commits = []
    for page in range(1, 11):
        batch = json.loads(request(f'{api}/search/commits?{query}&page={page}', token, True))
        if batch['incomplete_results'] or batch['total_count'] > 1000:
            raise ValueError('Commit search is incomplete')
        commits.extend(batch['items'])
        if len(commits) >= batch['total_count']:
            if len({item['sha'] for item in commits}) != batch['total_count']:
                raise ValueError('Commit search changed during pagination')
            break
    else:
        raise ValueError('Commit pagination limit reached')
    return html, json.dumps(repos), json.dumps({'items':commits,'total_count':len(commits),'incomplete_results':False})

LIGHT = dict(bg='#e7e3dc', panel='#f5f2ec', header='#eeebe4', line='#d5cec3', ink='#272722', mute='#5f5e55', grid='#dfd9ce', accent='#006e69', levels=['#e8e3d9','#c5dbd2','#8ebdb2','#41958a','#006e69'], palette=['#006e69','#80611f','#48678d','#83556a','#53643c','#797367'])
DARK = dict(bg='#161917', panel='#1d211e', header='#222723', line='#353c36', ink='#f0eee7', mute='#b4bab1', grid='#353c36', accent='#78cbb7', levels=['#303832','#264c43','#336c5e','#4f9c8a','#88dac3'], palette=['#78cbb7','#cfb16c','#8eadce','#ca93aa','#a9bd82','#9caba1'])

def fmt(d):
    return f'{d:%b} {d.day}, {d.year}'

def draw(days, repos, commits, colors, mobile):
    c = colors
    cols = 1 if mobile else 2
    w, h, gap, pad = 386, 232, 8, 10
    W, H = w*cols + gap*(cols-1) + 2*pad, h*(4//cols) + gap*(4//cols-1) + 2*pad + 36
    end = max(d for d,_ in days)
    counts = dict(days)
    start = end - timedelta(days=363)
    total = sum(n for d,n in days if d >= start)
    repo_names = Counter(item['repository']['name'] for item in commits['items'] if not item['repository'].get('private', True))
    langs = Counter(r.get('language') or 'Unclassified' for r in repos if not r['fork'])
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="title desc">',
           '<title id="title">GitHub activity</title>',
           f'<desc id="desc">{total:,} profile contributions in 52 weeks. {sum(repo_names.values()):,} public commit search results. {sum(langs.values())} original public repositories.</desc>',
           f'<style>text{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;fill:{c["ink"]};font-variant-numeric:tabular-nums}}.muted{{fill:{c["mute"]}}}</style>']

    def add(s): out.append(s)
    def rect(x,y,ww,hh,fill,rx=0,stroke=None):
        add(f'<rect x="{x:g}" y="{y:g}" width="{ww:g}" height="{hh:g}" rx="{rx}" fill="{fill}"'+(f' stroke="{stroke}"' if stroke else '')+'/>')
    def label(x,y,s,sz=12,wt=400,muted=False,anchor='start'):
        add(f'<text x="{x:g}" y="{y:g}" font-size="{sz}" font-weight="{wt}" text-anchor="{anchor}"'+(' class="muted"' if muted else '')+f'>{escape(str(s))}</text>')
    def line(x1,y1,x2,y2,color):
        add(f'<path d="M{x1:g} {y1:g}H{x2:g}" stroke="{color}"/>' if y1==y2 else f'<path d="M{x1:g} {y1:g}L{x2:g} {y2:g}" stroke="{color}"/>')
    def panel(i,title,meta):
        x=pad+(i%cols)*(w+gap)
        y=36+pad+(i//cols)*(h+gap)
        add(f'<g transform="translate({x} {y})">')
        rect(.5,.5,w-1,h-1,c['panel'],6,c['line'])
        rect(1,1,w-2,33,c['header'],5)
        line(1,35,w-1,35,c['line'])
        label(14,23,title,15,650)
        label(w-14,23,meta,11,500,True,'end')

    rect(.5,.5,W-1,H-1,c['bg'],8,c['line'])
    label(pad+3,29,'GitHub activity',17,660)
    label(W-pad-3,29,'Through '+fmt(end),12,500,True,'end')

    panel(0,'Contribution trend','52 WEEKS')
    label(14,73,f'{total:,}',29,660)
    label(14,91,'Profile contributions',11,500,True)
    weeks = [sum(counts.get(start+timedelta(days=7*i+j),0) for j in range(7)) for i in range(52)]
    step = max(1, math.ceil(max(weeks)/4/25)*25) if max(weeks)>40 else max(1,math.ceil(max(weeks)/4))
    top = step*4
    chart_x, chart_r, chart_y, base = 46, w-16, 106, 197
    for i in range(5):
        yy=base-(base-chart_y)*i/4
        line(chart_x,yy,chart_r,yy,c['grid'])
        label(chart_x-7,yy+3,f'{i*step:,}',9,450,True,'end')
    pts=[(chart_x+(chart_r-chart_x)*i/51,base-(base-chart_y)*n/top) for i,n in enumerate(weeks)]
    trace=' L'.join(f'{x:.2f} {y:.2f}' for x,y in pts)
    add(f'<path d="M{chart_x} {base} L{trace} L{chart_r} {base} Z" fill="{c["accent"]}" fill-opacity=".09"/>')
    add(f'<path d="M{trace}" fill="none" stroke="{c["accent"]}" stroke-width="1.9" stroke-linejoin="round" stroke-linecap="round"/>')
    for i in (0,13,26,39,51):
        label(pts[i][0],216,(start+timedelta(weeks=i)).strftime('%b'),10,500,True,'middle')
    add('</g>')

    panel(1,'Contribution calendar','26 WEEKS')
    sunday=end-timedelta(days=(end.weekday()+1)%7 + 25*7)
    cells=[(sunday+timedelta(days=7*i+j),i,j) for i in range(26) for j in range(7)]
    active=sum(bool(counts.get(day)) for day,_,_ in cells if day<=end)
    label(14,73,str(active),29,660)
    label(14,91,'Active days',11,500,True)
    for j,name in ((1,'M'),(3,'W'),(5,'F')):
        label(14,123+j*11.6,name,9,550,True)
    for day,i,j in cells:
        if day>end: continue
        n=counts.get(day,0)
        level=0 if not n else 1 if n<5 else 2 if n<15 else 3 if n<50 else 4
        x,y=34+i*12.8,114+j*11.6
        rect(x,y,10.4,9.4,c['levels'][level],1.5)
        if j==0 and (i==0 or 1<=day.day<=7) and (i<23 or day.day<=3):
            label(x,108,day.strftime('%b'),10,500,True)
    label(34,215,'Daily contributions',10,500,True)
    label(w-108,215,'0',10,500,True,'end')
    for i,col in enumerate(c['levels']):
        rect(w-102+i*12,206,9,9,col,1.5)
    label(w-14,215,'50+',10,500,True,'end')
    add('</g>')

    panel(2,'Public commits by repository','TOP 5 · 1 YEAR')
    rows=repo_names.most_common(5)
    label(14,73,f'{sum(repo_names.values()):,}',29,660)
    label(14,91,'Commits found in GitHub public search',11,500,True)
    max_count=max((n for _,n in rows),default=1)
    for i,(name,n) in enumerate(rows):
        y=117+i*20
        label(14,y,name if len(name)<=21 else name[:20]+'…',11,550)
        rect(170,y-8,169,6,c['grid'],2)
        rect(170,y-8,169*n/max_count,6,c['accent'],2)
        label(w-15,y,n,11,600,False,'end')
    if not rows:
        label(14,130,'No public commits found in this window.',11,500,True)
    add('</g>')

    panel(3,'Repository languages','PUBLIC · NO FORKS')
    entries=sorted(langs.items(),key=lambda a:(-a[1],a[0]))
    if len(entries)>5:
        entries=entries[:5]+[('Other',sum(n for _,n in entries[5:]))]
    n_repo=sum(langs.values())
    center_x, center_y, radius = 83,132,51
    circumference=2*math.pi*radius
    add(f'<circle cx="{center_x}" cy="{center_y}" r="{radius}" fill="none" stroke="{c["grid"]}" stroke-width="12"/>')
    offset=0
    for i,(lang,n) in enumerate(entries):
        length=n/n_repo*circumference
        visible=min(circumference,max(0,length-(1.8 if len(entries)>1 else 0)))
        col=c['palette'][i]
        add(f'<circle cx="{center_x}" cy="{center_y}" r="{radius}" fill="none" stroke="{col}" stroke-width="12" stroke-dasharray="{visible:.2f} {circumference-visible:.2f}" stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 {center_x} {center_y})"/>')
        offset+=length
        y=132+(i-(len(entries)-1)/2)*19
        add(f'<circle cx="163" cy="{y-4:g}" r="3.5" fill="{col}"/>')
        label(175,y,lang,12,500)
        label(w-15,y,n,12,600,False,'end')
    label(center_x,136,n_repo,26,660,False,'middle')
    label(center_x,154,'repos',11,500,True,'middle')
    label(14,215,'One primary language per repository',10,500,True)
    add('</g></svg>')
    return '\n'.join(out)+'\n'

def main():
    import os
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,default=Path('resources/activity'))
    args=p.parse_args()
    html,raw_repos,raw_commits=get_data(os.getenv('GH_TOKEN',''))
    days=Calendar(html).series()
    repos,commits=json.loads(raw_repos),json.loads(raw_commits)
    if commits['incomplete_results'] or commits['total_count']!=len(commits['items']):
        raise ValueError('Commit results are incomplete')
    args.out.mkdir(parents=True,exist_ok=True)
    for theme,colors in [('light',LIGHT),('dark',DARK)]:
        for size in ('wide','compact'):
            (args.out/f'{theme}-{size}.svg').write_text(draw(days,repos,commits,colors,size=='compact'),encoding='utf-8')
    print(f'Generated 4 variants through {days[-1][0]}.')

if __name__=='__main__':
    main()
