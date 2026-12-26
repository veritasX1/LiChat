"""Zwei simulierte Meshtastic-Knoten und die „Luft“ dazwischen. Läuft im Kasten ohne Netz."""
import os,socket,subprocess,sys,threading,time,random
sys.path.insert(0,'/lichat')
from lichat import lichat_core as c
def vi(n):
    o=b''
    while n>127: o+=bytes([n&127|128]); n>>=7
    return o+bytes([n])
def num(f,v): return vi(f<<3)+vi(v)
def by(f,v): return vi(f<<3|2)+vi(len(v))+v
def fx(f,v): return vi(f<<3|5)+v.to_bytes(4,'little')
def fields(d):
    i=0;o=[]
    def rv():
        nonlocal i
        n=s=0
        while True:
            b=d[i];i+=1;n|=(b&127)<<s;s+=7
            if b<128:return n
    while i<len(d):
        t=rv();w=t&7
        if w==0:o.append((t>>3,rv()))
        else:
            l=rv() if w==2 else 4 if w==5 else 8
            o.append((t>>3,d[i:i+l]));i+=l
    return o
def frame(m): return b'\x94\xc3'+len(m).to_bytes(2,'big')+m
class Knoten:
    def __init__(s,nr,port,region):
        s.nr=nr; os.makedirs(f'/tmp/k{nr}',exist_ok=True)
        s.log=open(f'/tmp/k{nr}.log','w'); s.region=region; s.port=port; s.start()
        s.kunde=None; s.luft=[]; s.gesendet=0
    def start(s):
        s.p=subprocess.Popen(['/m/usr/bin/meshtasticd','-s','-d',f'/tmp/k{s.nr}','-h',str(s.nr),'-p',str(s.port)],stdout=s.log,stderr=s.log)
    def verbinden(s):
        for _ in range(100):
            try: s.s=socket.create_connection(('127.0.0.1',s.port)); break
            except OSError: time.sleep(.1)
        s.s.settimeout(None)
    def lauf(s):
        b=b''
        while True:
            try: x=s.s.recv(4096)
            except OSError: return
            if not x: return
            b+=x
            while True:
                i=b.find(b'\x94\xc3')
                if i<0: b=b[-1:]; break
                b=b[i:]
                if len(b)<4 or len(b)<4+int.from_bytes(b[2:4],'big'): break
                l=int.from_bytes(b[2:4],'big'); m,b=b[4:4+l],b[4+l:]
                f=fields(m)
                if f and f[0][0]==2:
                    p=dict(fields(f[0][1])); d=dict(fields(p[4])) if 4 in p else {}
                    if d.get(1)==69:          # SIMULATOR_APP: das ginge jetzt in die Luft
                        s.gesendet+=1
                        for q in s.luft: q.s.sendall(frame(by(1,f[0][1])))
                        continue
                if s.kunde: s.kunde(frame(m))
def bau(region=3):
    ks=[Knoten(101,4401,region),Knoten(102,4402,region)]
    for k in ks: k.verbinden()
    if region:
        for k in ks:
            time.sleep(.5)
            lora=num(1,1)+num(7,region)+num(8,3)+num(9,1)
            adm=by(34,by(6,lora))
            k.s.sendall(frame(num(3,1))); time.sleep(1)
            k.s.sendall(frame(by(1,fx(2,k.nr)+by(4,num(1,6)+by(2,adm))+fx(6,random.getrandbits(31)|1))))
        time.sleep(4)
        for k in ks:
            if k.p.poll() is not None: k.start()
            k.s.close(); k.verbinden()
    ks[0].luft=[ks[1]]; ks[1].luft=[ks[0]]
    for k in ks: threading.Thread(target=k.lauf,daemon=True).start()
    return ks
