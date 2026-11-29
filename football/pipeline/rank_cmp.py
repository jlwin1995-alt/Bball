"""Does the order of the plays list matter? Replays every graded slate with the list rules and compares sort orders (blend, model confidence, market price, smallest / largest model-market gap, most books): hit rate of the top 5 / 10 / 15 per slate against random draws.

    python -m pipeline.rank_cmp        # needs data/log lines, accuracy and cfb logs
"""
import csv,collections,json,math,random
from pipeline import cal_prob as K, config as C, prob
from pipeline.model import load_weekly
from pipeline.cfb_model import load_rows

def college():
    SPC=json.load(open('site/data/cfb/lines.json'))['specs']
    wk=collections.defaultdict(dict);gl=collections.defaultdict(lambda:collections.defaultdict(dict))
    for r in load_rows("data/raw/cfb_weekly.csv"):
        wk[int(r["week"])][r["playerId"]]=r
        for st,col in K.COL.items(): gl[r["playerId"]][st][int(r["week"])]=r[col]
    fr={(x["player_id"],int(x["week"])):x for x in csv.DictReader(open("data/log/cfb_log.csv")) if x["season"]=="2026"}
    last={}
    for x in csv.DictReader(open("data/log/cfb_lines_log.csv")):
        if x["cons_line"] and x["stat"] in('rec','rushY') and x['stat'] in SPC: last[(x["player_id"],x["stat"],int(x["week"]))]=x
    out=[]
    for (pid,st,w),x in last.items():
        a,lg=wk[w].get(pid),fr.get((pid,w))
        if not a or not lg or int(x['n_books'] or 0)<2: continue
        pr,line,v=float(lg["p_"+st] or 0),float(x["cons_line"]),a[K.COL[st]]
        if not pr or v==line: continue
        o,u=prob.sides(line,pr,SPC[st])
        if u<o or u<.62 or not .55<=pr/line<=1.6: continue
        prior=[g for ww,g in sorted(gl[pid][st].items()) if ww<w]
        if len(prior)<4: continue
        if sum(g>line for g in prior[-10:])/len(prior[-10:])>=.4: continue        # college rule: cleared the line in 40%+ of games
        mk=1-float(x['cons_p_over'])
        out.append(dict(w=w,st=st,hit=int(v<line),conf=u,mk=mk,blend=mk+.25*(u-mk),gap=u-mk,books=int(x['n_books'])))
    return out

def nfl():
    SP={v[0]:dict(a=v[2],b=v[3],law=v[4]) for v in C.ODDS_MARKETS.values()}
    wk=collections.defaultdict(dict)
    for r in load_weekly("data/raw/weekly.csv"): wk[int(r["week"])][r["player_id"]]=r
    by=collections.defaultdict(list)
    for x in csv.DictReader(open("data/log/accuracy_log.csv")):
        if x["season"]=="2026": by[x["player_id"]].append((int(x["week"]),x))
    last={}
    for x in csv.DictReader(open("data/log/lines_log.csv")):
        if not x["cons_line"] or x["stat"] not in('rec','recY'): continue
        for w,lg in by.get(x["player_id"],[]):
            if lg["kickoff"][:10]==x["commence"][:10]: last[(x["player_id"],x["stat"],w)]=(x,lg)
    out=[]
    for (pid,st,w),(x,lg) in last.items():
        a=wk[w].get(pid)
        if not a or int(x['n_books'] or 0)<2 or (x["team"],w) in (("ATL",8),("TB",8)): continue
        pr,line,v=float(lg["p_"+st] or 0),float(x["cons_line"]),a[K.COL[st]]
        if not pr or v==line or not .55<=pr/line<=1.6: continue
        o,u=prob.sides(line,pr,SP[st])
        if u<o or u<.62: continue
        mk=1-float(x['cons_p_over'])
        out.append(dict(w=w,st=st,hit=int(v<line),conf=u,mk=mk,blend=mk+.25*(u-mk),gap=u-mk,books=int(x['n_books'])))
    return out

def report(name,R):
    weeks=sorted({r['w'] for r in R})
    print(f"\n== {name}: {len(R)} eligible plays over {len(weeks)} slates (weeks {weeks[0]}-{weeks[-1]}), family hit rate {sum(r['hit'] for r in R)/len(R)*100:.1f}%")
    orders={'blend (market + 0.25 x gap)':lambda r:-r['blend'],'model confidence':lambda r:-r['conf'],'market price (highest Under price)':lambda r:-r['mk'],'smallest gap (model - market)':lambda r:r['gap'],'largest gap (model - market)':lambda r:-r['gap'],'most books':lambda r:-r['books']}
    for N in (5,10,15):
        print(f"  top {N} per slate:")
        for lab,key in orders.items():
            h=n=0;per=[]
            for w in weeks:
                S=sorted([r for r in R if r['w']==w],key=key)[:N]
                h+=sum(r['hit'] for r in S);n+=len(S);per.append(f"{sum(r['hit'] for r in S)}/{len(S)}")
            print(f"    {lab:36} {h:3}/{n:3} = {h/n*100:4.1f}%   by week {' '.join(per)}")
    # random baseline: expected hit rate and the spread of 5000 random top-10 draws
    random.seed(1);sims=[]
    for _ in range(4000):
        h=0
        for w in weeks:
            S=[r for r in R if r['w']==w];S=random.sample(S,min(10,len(S)));h+=sum(r['hit'] for r in S)
        sims.append(h)
    n10=sum(min(10,len([r for r in R if r['w']==w])) for w in weeks);sims.sort()
    print(f"  random top-10 per slate: mean {sum(sims)/len(sims)/n10*100:.1f}%, middle 90% range {sims[200]/n10*100:.1f}-{sims[3800]/n10*100:.1f}% (n {n10})")
    # by confidence and by gap quintile
    for lab,key,cuts in (('confidence',lambda r:r['conf'],(.62,.68,.75,.85,1.1)),('gap (model - market)',lambda r:r['gap'],(0,.1,.2,.3,.6))):
        print(f"  by {lab}:",'  '.join(f"{cuts[i]:.2f}-{cuts[i+1]:.2f}: {sum(r['hit'] for r in R if cuts[i]<=key(r)<cuts[i+1])}/{len([r for r in R if cuts[i]<=key(r)<cuts[i+1]])}" for i in range(len(cuts)-1)))
report('College (receptions + rushing Unders; cleared <40%; ratio .55-1.6; 2+ books; 62%+)',college())
report('NFL (receptions + receiving yards Unders; ratio .55-1.6; 2+ books; 62%+)',nfl())
