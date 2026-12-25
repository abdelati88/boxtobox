"""Plays Mozart's K. 525 (public domain score, typeset by the Mutopia Project) with real string recordings (VSCO 2 Community Edition, CC0).
Only needed to rebuild the ready-made blocks in music/. The daily job never runs this."""
import concurrent.futures as cf, os, re, subprocess, sys
from urllib.parse import quote
import mido, numpy as np, soundfile as sf
from scipy.signal import butter, fftconvolve, sosfilt

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.expanduser(os.environ.get('B2B_SAMPLES', '~/.cache/box-to-box-samples')) + '/strings/'
SR = 48000; BPM = 126; Q = 60 / BPM; PRE = .10      # PRE: sound kept before the first beat, so blocks join without a click


def load(p):
    m=mido.MidiFile(p); tpb=m.ticks_per_beat; T=[]
    for i,t in enumerate(m.tracks):
        a=0;on={};out=[];nm='';prog=None
        for e in t:
            a+=e.time
            if e.type=='track_name': nm=e.name
            if e.type=='program_change': prog=e.program
            if e.type in('note_on','note_off'):
                if e.type=='note_on' and e.velocity>0: on.setdefault(e.note,[]).append((a,e.velocity))
                elif on.get(e.note): s,v=on[e.note].pop(0); out.append((s/tpb,(a-s)/tpb,e.note,v))
        meta=[(e.type,getattr(e,'tempo',None) or (getattr(e,'numerator',''),getattr(e,'denominator',''))) for e in t if e.type in('set_tempo','time_signature')]
        if out or meta: T.append((nm,prog,sorted(out),meta[:3]))
    return T


def parse(p):
    s=open(p,encoding='latin-1').read(); s=re.sub(r'//.*','',s); toks=re.split(r'(<\w+>)',s); base='';G={};Gr={};R=[]
    for h,b in zip(toks[1::2],toks[2::2]):
        d={}; 
        for m in re.finditer(r'(\w+)=(.*?)(?=\s+\w+=|\s*$)',b.replace('\n',' \n').strip(),re.S): d[m.group(1)]=m.group(2).strip()
        if h=='<control>': base=d.get('default_path','')
        elif h=='<global>': G=d
        elif h=='<group>': Gr=d
        elif h=='<region>': r={**G,**Gr,**d}; r['path']=(base+r['sample']).replace('\\','/'); R.append(r)
    return R


INS = {k: parse(os.path.join(HERE, k + '.sfz')) for k in ('ViolinEnsSusVib', 'ViolinEnsSpic', 'ViolaEnsSusVib', 'ViolaEnsSpic', 'CelloEnsSusVib', 'CelloEnsSpic', 'ContrabassSpic')}


def pick(ins,n,v,rr):
    C=[r for r in INS[ins] if int(r.get('lokey',0))<=n<=int(r.get('hikey',127)) and int(r.get('lovel',0))<=v<=int(r.get('hivel',127))]
    if not C:
        C=sorted(INS[ins],key=lambda r:abs(int(r['pitch_keycenter'])-n)); k=int(C[0]['pitch_keycenter']); C=[r for r in C if int(r['pitch_keycenter'])==k and int(r.get('lovel',0))<=v<=int(r.get('hivel',127))] or C[:1]
    return C[rr%len(C)]
CACHE={}
def fetch(p):
    f=ROOT+p
    if not os.path.exists(f):
        os.makedirs(os.path.dirname(f),exist_ok=True); u='https://raw.githubusercontent.com/sgossner/VSCO-2-CE/SFZ/'+quote(p); subprocess.run(['curl','-s','-f','-m','60','-o',f,u])
    return os.path.exists(f)
def smp(r,n):
    k=(r['path'],n)
    if k not in CACHE:
        x,sr=sf.read(ROOT+r['path'],always_2d=True); 
        if x.shape[1]==1: x=np.repeat(x,2,1)
        e=np.abs(x).max(1); a=np.argmax(e>.04*e.max()); x=x[max(0,a-int(.004*sr)):]
        cents=100*(n-int(r['pitch_keycenter']))+float(r.get('tune',0)); ratio=2**(cents/1200)*sr/SR; t=np.arange(0,len(x)-1,ratio); i=t.astype(int); f=(t-i)[:,None]; x=x[i]*(1-f)+x[i+1]*f
        CACHE[k]=x*10**((float(r.get('volume',0))-20)/20)
    return CACHE[k]
def note(bus,ins,n,v,t,d,g,pan,rel=.16,att=0.,rr=0):
    x=smp(pick(ins,n,v,rr),n); L=int((d+rel)*SR); x=x[:L].copy(); h=int(d*SR); e=np.ones(len(x)); R=max(1,len(x)-h)
    if len(x)>h: e[h:]=np.cos(np.linspace(0,np.pi/2,len(x)-h))**1.5
    if att: a=int(att*SR); e[:a]*=np.linspace(0,1,a)
    x=x*e[:,None]*g; m=x.mean(1); s=(x[:,0]-x[:,1])*.35; l=np.cos((pan+1)*np.pi/4)*1.414; r=np.sin((pan+1)*np.pi/4)*1.414; y=np.stack([m*l+s,m*r-s],1); o=int(t*SR); 
    if o<0: y=y[-o:]; o=0
    y=y[:max(0,len(bus)-o)]; bus[o:o+len(y)]+=y
def plan(bars,dyn):
    """bars: score bar numbers in playing order; dyn: loudness per bar (0..1)"""
    T=[t[2] for t in load(os.path.join(HERE, 'k525_mvt1.mid')) if t[2]]; ev=[]; rng=np.random.default_rng(5)
    for o,b in enumerate(bars):
        for part,tr in enumerate(T):
            for s,d,n,v in tr:
                a=s-4*(b-1)
                if 0<=a<4-1e-6: ev.append((part,o*4+a,min(d,4*len(bars)-(o*4+a)),n,dyn[o],b,a))
                elif a<0<a+d and (o==0 or bars[o-1]!=b-1): ev.append((part,o*4,min(a+d,4),n,dyn[o]*.9,b,0.))      # note tied in from the bar before
    return ev,rng
def play(bars,dyn,tail=2.4):
    ev,rng=plan(bars,dyn); N=int((PRE+len(bars)*4*Q+tail)*SR); buses=[np.zeros((N,2)) for _ in range(5)]
    MAP=[('ViolinEns',-.42,1.0),('ViolinEns',-.12,.8),('ViolaEns',.18,.9),('CelloEns',.42,1.0)]; need=set(); J=[]
    for i,(p,s,d,n,dy,b,a) in enumerate(sorted(ev,key=lambda e:(e[1],e[0]))):
        fam,pan,g=MAP[p]; acc=1.0 if a%1==0 else .86; acc*=1.08 if a%4==0 else 1; vel=int(np.clip(118*dy*acc+rng.normal(0,3),20,127)); t=s*Q+rng.normal(0,.0045); L=d*Q; G=g*(.35+.65*dy*acc)
        short=d<=.52
        if short:
            J.append((p,fam+'Spic',n,vel,t,min(L*1.5,.42),G*1.05,pan,.25,0.,i))
            if d>.3: J.append((p,fam+'SusVib',n,vel,t,L*.55,G*.45,pan,.10,.008,i))
        else:
            hold=.74 if d<=1.01 else .95
            J.append((p,fam+'SusVib',n,vel,t,L*hold,G*.92,pan,.20,.004,i)); J.append((p,fam+'Spic',n,vel,t,.30,G*.75,pan,.2,0.,i))
        if p==3: J.append((4,'ContrabassSpic' if short or d<=1.01 else 'ContrabassSpic',n-12 if n-12>=24 else n,vel,t+.004,min(max(L*.9,.25),.9),G*.75,.25,.25,0.,i))
    paths={pick(j[1],j[2],j[3],j[10])['path'] for j in J}; print(len(J),'notes,',len(paths),'samples')
    with cf.ThreadPoolExecutor(8) as ex: ok=list(ex.map(fetch,paths)); assert all(ok),[p for p,q in zip(paths,ok) if not q][:3]
    for j in J: note(buses[j[0]],*j[1:4],j[4]+PRE,*j[5:7],pan=j[7],rel=j[8],att=j[9],rr=j[10])
    dry=sum(buses)
    # a warm hall: early reflections + 1.5 s decay
    r=np.random.default_rng(3); L=int(2.4*SR); t=np.arange(L)/SR; ir=r.standard_normal((L,2))*np.exp(-t*6.91/2.0)[:,None]; ir=sosfilt(butter(1,[180,5200],'bp',fs=SR,output='sos'),ir,axis=0); ir[:int(.018*SR)]=0
    for ms,q in ((11,.5),(17,.42),(23,.36),(31,.3),(41,.22)): i=int(ms/1000*SR); ir[i]+=[q*9,q*8]
    ir/=np.sqrt((ir**2).sum(0)); wet=np.stack([fftconvolve(dry[:,c],ir[:,c])[:N] for c in (0,1)],1)
    return dry*.80+wet*.92
