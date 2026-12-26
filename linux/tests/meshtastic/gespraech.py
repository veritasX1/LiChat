import sys,threading,time,socket; sys.path[:0]=['/p','/lichat','/lichat/tests']
from luft import *
from gi.repository import GLib
import unittest, test_account
from lichat import funk, mesh
def tuer(k,port):
    """Der Träger spricht über diese Tür mit dem Knoten; Simulationspakete bleiben in der Luft."""
    srv=socket.create_server(('127.0.0.1',port))
    def lauf():
        while True:
            s,_=srv.accept(); k.kunde=lambda m,s=s: s.sendall(m)
            while True:
                try: x=s.recv(4096)
                except OSError: x=b''
                if not x: k.kunde=None; break
                k.s.sendall(x)
    threading.Thread(target=lauf,daemon=True).start()
class T(test_account.Base):
    def spin(self,until,s=60):
        e=time.monotonic()+s
        while not until() and time.monotonic()<e: GLib.MainContext.default().iteration(False); time.sleep(.005)
        self.assertTrue(until())
    def test(self):
        max_,erika=self.person('max'),self.person('erika'); cid=max_.start(['erika'])
        for _ in range(2): erika.fetch(),max_.fetch()
        talks=[]
        for a,p in ((max_,5401),(erika,5402)):
            said,news=[],[]
            m=mesh.Mesh(f'127.0.0.1:{p}',said.append)
            t=funk.Talk(a,cid,lambda x,b,said=said:said.append(x),news.extend,lambda r,said=said:said.append('ENDE '+str(r)),lambda j:j(),m)
            t.said,t.got=said,news; t.open(); talks.append(t)
        a,b=talks
        self.spin(lambda: a.epoch is not None and b.epoch is not None,20)
        for wer,text in ((a,'Hallo Erika'),(b,'Hallo Max, das hier ist ein längerer Text, der in mehrere Teile zerfällt, damit auch das geprüft ist. '*2)):
            t0=time.monotonic(); wer.send(text.strip()[:200]); self.spin(lambda: 'Angekommen.' in wer.said,90)
            print(len(text.strip()[:200]),'Zeichen angekommen nach',round(time.monotonic()-t0,1),'s')
        print([ (m['from'],m['text'][:30],m.get('mesh')) for m in erika.chats[cid]['messages']])
        print([ (m['from'],m['text'][:30],m.get('mesh')) for m in max_.chats[cid]['messages']])
        # der Funk des anderen fällt aus
        ks[0].luft=[]; ks[1].luft=[]; a.said.clear(); a.send('Hört mich wer?'); self.spin(lambda: any('gehört' in x for x in a.said),40); print(a.said)
        a.close(); b.close(); self.spin(lambda: a.carrier.line is None,5)
ks=bau(); tuer(ks[0],5401); tuer(ks[1],5402)
if len(sys.argv)>1:
    pass
unittest.main(argv=['x'])
