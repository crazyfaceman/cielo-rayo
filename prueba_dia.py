import datetime as dt, numpy as np
import nubes as N
from fetch_glm import list_keys, start_of, download
now=dt.datetime.now(dt.timezone.utc)
def ks(p):
    out=[]
    for h in range(9,now.hour+1): out+=list_keys(f"{p}/{now:%Y}/{now.timetuple().tm_yday:03d}/{h:02d}/")
    return {start_of(k).replace(second=0):k for k in out}
m,c,a_=ks("ABI-L2-ACMF"),ks("ABI-L2-CODF"),ks("ABI-L2-ACHAF")
for t in sorted(m):
    if t.minute%20 and t.hour<12: continue
    a,_=N.sample(download(m[t])[1],"BCM"); g=np.where(np.isnan(a),0,np.where(a>.5,3,1))
    cod=None
    if t in c:
        cod,_=N.sample(download(c[t])[1],"COD"); th_=(g==3)&(cod<N.THIN); g[th_]=4
        if t in a_: g[th_&(N.sample(download(a_[t])[1],"HT")[0]>=N.HIGH)]=2
    r=[]
    for n,la,lo in [("Quilaco",-39.335,-71.815),("LosNevados",-39.322,-71.846),("Pucon",-39.2725,-71.978)]:
        i=round((N.LAT0-la)/N.STEP); j=round((lo-N.LON0)/N.STEP)
        w=np.ones((5,5)); w[1:4,1:4]=2; b=g[i-2:i+3,j-2:j+3]; al=(w*(b>0)).sum()
        tk=(w*(b==3)).sum()/al; th=(w*(b==2)).sum()/al
        lw=(w*(b==4)).sum()/al; ef=100*tk+20*th+60*lw; r.append(f"{n} densa {tk:.2f} cirro {th:.2f} baja {lw:.2f} ef {ef:.0f} {'despejado' if ef<15 else 'may.desp' if ef<40 else 'parcial' if ef<65 else 'NUBLADO'}")
    print("DIA",(t-dt.timedelta(hours=3)).strftime("%H:%M"),"|"," | ".join(r),flush=True)
