"""A real drummer's kit (Virtuosity Drums, CC0) playing a light groove under Mozart.
Only needed to rebuild the ready-made blocks in music/. The daily job never runs this."""
import os,subprocess,numpy as np,soundfile as sf,librosa,concurrent.futures as cf
from scipy.signal import butter,sosfilt,sosfiltfilt
from scipy.ndimage import uniform_filter1d
SR=48000; BPM=126; S16=60/BPM/4; PRE=.10; ROOT=os.path.expanduser(os.environ.get('B2B_SAMPLES','~/.cache/box-to-box-samples'))+'/kit/'; URL='https://raw.githubusercontent.com/sfzinstruments/virtuosity_drums/HEAD/'
MIX={'kick':dict(kickmic=1.0,oh=.55,room=.40),'snare':dict(snaremic=.85,oh=.80,room=.45),'hh':dict(oh=1.0,snaremic=.25,room=.35),'crash':dict(oh=.9,room=.6),'htom':dict(snaremic=.35,mid=.7,oh=.8,room=.4),'ltom':dict(kickmic=.35,mid=.7,oh=.8,room=.4)}
NAME={'kick':('kick','kick_snon',4,4),'snare':('snare','snare_center',36,0),'hh':('hh','hh_closed',4,4),'hho':('hh','hh_half',4,4),'crash':('crash','crash_crash',3,4),'htom':('htom','htom_center',16,0),'ltom':('ltom','ltom_center',16,0)}
def path(mic,inst,vl,rr): fam,stem,_,_=NAME[inst]; return f'Samples/{mic}/{fam}/{mic}_{stem}_vl{vl}'+(f'_rr{rr}' if rr else '')+'.flac'
def get(p):
    f=ROOT+p
    if not os.path.exists(f): os.makedirs(os.path.dirname(f),exist_ok=True); subprocess.run(['curl','-s','-f','-m','60','-o',f,URL+p])
    return os.path.exists(f)
C={}
def smp(p):
    if p not in C:
        x,sr=sf.read(ROOT+p,always_2d=True); x=np.repeat(x,2,1) if x.shape[1]==1 else x[:,:2]; C[p]=x if sr==SR else librosa.resample(x.T,orig_sr=sr,target_sr=SR).T
    return C[p]
def groove(part,seed):
    """part: 'B1','B2' = two quiet bars, 'X' = one bar of drums alone, 'C' = the build-up, 'D' = the key moment, 'E' = after it."""
    rng=np.random.default_rng(seed); ev=[]
    bars={'B1':[(0,.72),(1,.72)],'B2':[(2,.72),(3,.72)],'X':[(0,.80)],'C':[(0,.72),(1,.72),(2,.72),(3,.85)],'D':[(0,1),(1,1),(2,1),(3,1)],'E':[(0,.9),(1,.9),(2,.9),(3,.9)]}[part]
    for i,(b,l) in enumerate(bars):
        n=lambda k,s,v: ev.append((k,(i*16+s)*S16,v*l,s))
        goal=part=='D' and b==0; last=part=='C' and b==3; full=part in 'DE'
        n('kick',0,1.0 if goal else .9); n('kick',6,.55); n('kick',8 if b%2==0 else 10,.8)
        if (b==3 and not last) or part=='X': n('kick',14,.5)
        n('snare',4,.88)
        if not last: n('snare',12,.92)
        for s,v in ((7,.16),(9,.2)): n('snare',s,v)
        if part=='X': n('snare',15,.34)
        if goal: n('crash',0,.95)
        for s in range(0,16,2):
            if goal and s==0: continue
            if last and s>=12: continue
            n('hho' if full and s%4==0 else 'hh',s,(.62 if s%4==0 else .42) if not full else (.72 if s%4==0 else .5))
        if b%2==1 and not last: n('hh',15,.3)
        if last:                                                   # drum fill that lifts into the key moment
            for s,k,v in ((12,'snare',.55),(13,'snare',.68),(14,'htom',.82),(15,'ltom',.95)): n(k,s,v)
    return ev,rng,len(bars)
def play(part,seed=4,tail=2.4):
    ev,rng,bars=groove(part,seed); N=int((PRE+bars*16*S16+tail)*SR); bus={k:np.zeros((N,2)) for k in ('kick','snare','hh','crash','tom')}; J=[]; last={}
    for i,t,v,s in sorted(ev,key=lambda e:e[1]):
        nv,nr=NAME[i][2:]; vl=int(np.clip(np.ceil(v*nv),1,nv)); rr=last.get(i,0)%nr+1 if nr else 0; last[i]=rr
        if not nr:                                                  # a real hand never lands twice on the same strength
            vl=int(np.clip(vl+rng.integers(-1,2),1,nv)); vl=vl-1 if vl==last.get(i+'v') and vl>1 else vl; last[i+'v']=vl
        J.append((i,t,v,vl,rr))
    need={path(m,i,vl,rr) for i,_,_,vl,rr in J for m in MIX['hh' if i=='hho' else i]}
    with cf.ThreadPoolExecutor(10) as ex: ok=dict(zip(need,ex.map(get,need)))
    miss=[p for p,o in ok.items() if not o]; print(len(J),'hits,',len(need),'recordings, missing',len(miss),miss[:3])
    for i,t,v,vl,rr in J:
        grp='hh' if i=='hho' else ('tom' if i in('htom','ltom') else i); x=None
        for m,g in MIX['hh' if i=='hho' else i].items():
            p=path(m,i,vl,rr)
            if not ok[p]: continue
            y=smp(p); x=y*g if x is None else (lambda a,b:(np.pad(a,((0,max(0,len(b)-len(a))),(0,0)))+np.pad(b,((0,max(0,len(a)-len(b))),(0,0)))))(x,y*g)
        if x is None: continue
        pk=np.abs(x).max(1); on=np.argmax(pk>.12*pk.max()); x=x[max(0,on-int(.002*SR)):]                      # start at the stroke itself
        late={'snare':.004,'hh':-.002}.get(grp,0); o=int(max(0,PRE+t+late+rng.normal(0,.0028))*SR); nv=NAME[i][2]; fine=v/(vl/nv); x=x*np.clip(fine,.6,1.05)
        if grp=='hh' : x=x[:int((.30 if i=='hho' else .16)*SR)]*np.linspace(1,0,int((.30 if i=='hho' else .16)*SR))[:len(x)][:,None]**.6
        L=min(len(x),N-o); bus[grp][o:o+L]+=x[:L]
    return bus
def process(bus,peaks=None):
    """peaks: loudest stroke of every drum in the whole song, so that all blocks keep one balance."""
    f=lambda k,x,*a:sosfilt(butter(*a,fs=SR,output='sos'),x,axis=0); db=lambda x:10**(x/20)
    found={}
    def lvl(x,n):
        found[n]=np.abs(x).max()+1e-9; return (peaks or found)[n]
    k=f('k',bus['kick'],2,35,'hp'); k=k+.5*f('k',k,1,[2200,5500],'bp'); k/=lvl(k,'k'); s=f('s',bus['snare'],2,120,'hp'); s=s+.35*f('s',s,1,[3000,7500],'bp'); s/=lvl(s,'s'); h=f('h',bus['hh'],2,320,'hp'); h/=lvl(h,'h'); c=f('c',bus['crash'],2,260,'hp'); c/=lvl(c,'c'); t=f('t',bus['tom'],2,70,'hp'); t/=lvl(t,'t')
    m=k*1.0+s*.80+h*.26+c*.42+t*.75
    e=np.sqrt(uniform_filter1d((m**2).mean(1),int(.012*SR))+1e-12); g=np.minimum(1,(db(-19)/e)**.55); g=uniform_filter1d(g,int(.006*SR)); m=m+1.1*m*g[:,None]                # parallel compression: body without killing the stroke
    return np.tanh(m*1.1)/1.1,found
