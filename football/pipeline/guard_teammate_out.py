"""Test (2026-12-07, user): drop receptions / receiving-yards Unders when a teammate who averaged 5+ targets is Out. Replays the NFL list rules over weeks 5-13 (rank_cmp.py
plus the 80% cap) and splits eligible plays by the guard. Research only; run with PYTHONPATH=. python3 pipeline/guard_teammate_out.py"""
import csv,collections,sys
pass
import importlib.util
src=open('pipeline/rank_cmp.py').read().split("report('College")[0]
ns={};exec(compile(src,'rc','exec'),ns)
# eligible NFL plays with identity
from pipeline import cal_prob as K, prob, config as C
from pipeline.model import load_weekly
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
tg=collections.defaultdict(dict)   # (team,week)->pid->targets
team_of={}
for w,d in wk.items():
    for pid,r in d.items():
        tg[(r["team"],w)][pid]=float(r.get("targets") or 0)
inj=collections.defaultdict(set)
for x in csv.DictReader(open("data/raw/injuries.csv")):
    if x["season"]=="2026" and x["report_status"] in("Out",) and x["position"] in("WR","TE","RB"): inj[(x["team"],int(x["week"]))].add(x["gsis_id"])
def avg_t(team,pid,w,n=4):
    v=[tg[(team,ww)].get(pid) for ww in range(w-n,w) if (team,ww) in tg and pid in tg[(team,ww)]]
    return sum(v)/len(v) if v else 0
def top(team,w,n=4):
    ids=set()
    for ww in range(w-n,w): ids|=set(tg.get((team,ww),{}))
    return sorted(ids,key=lambda p:-avg_t(team,p,w,n))
R=[]
for (pid,st,w),(x,lg) in last.items():
    a=wk[w].get(pid)
    if not a or int(x['n_books'] or 0)<2 or (x["team"],w) in (("ATL",8),("TB",8)): continue
    pr,line,v=float(lg["p_"+st] or 0),float(x["cons_line"]),a[K.COL[st]]
    if not pr or v==line or not .55<=pr/line<=1.6: continue
    o,u=prob.sides(line,pr,SP[st])
    if u<o or u<.62 or u>.80: continue
    team=x["team"]; tp=top(team,w); rank=tp.index(pid)+1 if pid in tp else 99
    outs=[p for p in inj.get((team,w),()) if p!=pid]
    out_t=max([avg_t(team,p,w) for p in outs],default=0)
    # teammate out among team's top-3 targets
    out_top3=any(p in tp[:3] for p in outs)
    R.append(dict(w=w,st=st,hit=int(v<line),rank=rank,out_t=out_t,out_top3=out_top3,name=x["name"],team=team,v=v,line=line))
def rep(lab,f):
    A=[r for r in R if f(r)];B=[r for r in R if not f(r)]
    h=lambda L:f"{sum(r['hit'] for r in L)}/{len(L)} = {100*sum(r['hit'] for r in L)/max(1,len(L)):.0f}%"
    print(f"{lab:62} flagged {h(A):14} | not flagged {h(B)}")
print(len(R),"eligible plays, hit",sum(r['hit'] for r in R))
rep("A: a teammate WR/TE/RB averaging 5+ targets is Out",lambda r:r['out_t']>=5)
rep("A2: a teammate averaging 4+ targets is Out",lambda r:r['out_t']>=4)
rep("B: a top-3 target teammate is Out",lambda r:r['out_top3'])
rep("C: player is his team's top-2 target and teammate 5+ out",lambda r:r['rank']<=2 and r['out_t']>=5)
rep("D: player is top-2 target (no injury condition)",lambda r:r['rank']<=2)
rep("E: player top-3 target and a top-3 teammate out",lambda r:r['rank']<=3 and r['out_top3'])
for r in R:
    if r['out_t']>=4: print(r['w'],r['name'],r['team'],r['st'],r['line'],'->',r['v'],'HIT' if r['hit'] else 'miss','rank',r['rank'],'out_t',round(r['out_t'],1))
print("--- receptions only")
R0=R; R=[r for r in R0 if r['st']=='rec']
rep("A rec only: teammate 5+ targets Out",lambda r:r['out_t']>=5)
rep("E rec only: top-3 player, top-3 teammate Out",lambda r:r['rank']<=3 and r['out_top3'])
rep("C rec only: top-2 player, teammate 5+ out",lambda r:r['rank']<=2 and r['out_t']>=5)
rep("F rec only: teammate 7+ targets Out (a true WR1/TE1)",lambda r:r['out_t']>=7)
print("--- by week, A (5+)")
for w in sorted({r['w'] for r in R}):
    f=[r for r in R if r['w']==w and r['out_t']>=5];n=[r for r in R if r['w']==w and r['out_t']<5]
    print(w,f"flagged {sum(r['hit'] for r in f)}/{len(f)}  not {sum(r['hit'] for r in n)}/{len(n)}")
