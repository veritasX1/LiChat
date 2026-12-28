"""Erzeugt faelle.json; aus der Wurzel aufrufen: python3 shared/mastodon/erzeugen.py. Die Texte zu html kommen aus dem Server der Brücke."""
import json,sys,hashlib
sys.path.insert(0,"server")
from lichat_server.fediverse import plain
M='<span class="h-card" translate="no"><a href="https://%s/@%s" class="u-url mention">@<span>%s</span></a></span>'
me=M%("m.example","erika","erika"); max_=M%("b.example","max","max"); lena=M%("c.example","lena","lena")
acct=lambda i,a,n,**k:{"id":i,"username":a.split("@")[0],"acct":a,"display_name":n,**k}
E,MA,L=acct("1","erika","Erika Mustermann"),acct("22","max@b.example","Max Mustermann"),acct("9","lena@c.example","Lena \u202eMuster")
men=lambda a:{k:a[k] for k in("id","username","acct")}
def post(i,by,to,html,at,**k):
    return {"id":i,"uri":"https://b.example/s/"+i,"url":"https://b.example/@x/"+i,"created_at":at,"edited_at":None,"visibility":"direct","sensitive":False,"spoiler_text":"","in_reply_to_id":None,"account":by,"content":html,"mentions":[men(t) for t in to],"media_attachments":[],"poll":None,**k}
cid=lambda *o:"masto:"+hashlib.sha256(("1@m.example\n"+",".join(sorted(o))).encode()).hexdigest()[:16]
mid=lambda i:hashlib.sha256(("m.example\n"+i).encode()).hexdigest()[:16]
P=[["@Erika@m.example ","m.example","erika"],["erika@m.example","m.example","erika"],["m.example","m.example",""],["https://m.example/@erika","m.example","erika"],["https://m.example","m.example",""],["https://m.example/","m.example",""],["https://m.example/@erika/","m.example","erika"],["social.m.example","social.m.example",""],
["erika",None,None],["@erika",None,None],["",None,None],["http://m.example",None,None],["erika@localhost",None,None],["https://erika:x@m.example/",None,None],["https://m.example:8443/",None,None],["https://m.example/@max@b.example",None,None],["erika@m.example/x",None,None],["127.0.0.1",None,None],["m..example",None,None]]
H=["<p>Hallo<br>Welt</p><p>Zweiter &amp; letzter</p>","<p>"+max_+" Kommst du?</p>",'<p><a href="https://x.example/a/b" rel="nofollow"><span class="invisible">https://</span><span class="ellipsis">x.example/a</span><span class="invisible">/b</span></a></p>','<a href="https://boese.example/">Hier zur Bank</a>',"<script>alert(1)</script>Text<style>p{}</style>","<ul><li>eins</li><li>zwei</li></ul>",'<a href="javascript:alert(1)">klick</a>',"","a\u202eb","<p>1 &lt; 2</p>"]
me_="erika@m.example"
# text after plain(), addresses of all in the circle (me too) → shown
F=[["@erika Hallo",[me_,"max@b.example"],"Hallo"],["@erika@m.example Hallo",[me_,"max@b.example"],"Hallo"],["@erika @max\n\nHallo @max",[me_,"max@b.example"],"Hallo @max"],["@lena Hallo",[me_,"max@b.example"],"@lena Hallo"],["@max@c.example Hallo",[me_,"max@b.example"],"@max@c.example Hallo"],["Hallo @erika",[me_,"max@b.example"],"Hallo @erika"],["@erika",[me_,"max@b.example"],""],["@Erika, schau",[me_,"max@b.example"],"@Erika, schau"]]
# own server m.example; circle → foreign mentions
X=[["Hallo",[]],["Frag @lena",["@lena"]],["Frag @lena@c.example!",["@lena@c.example"]],["Danke @max@b.example",[]],["Danke @MAX@b.example",[]],["Danke @max",["@max"]],["Ich bin @erika",[]],["Mail: lena@c.example",[]],["https://m.example/@lena",[]],["(@lena) und @paul.",["@lena","@paul"]],["@lena\n@lena",["@lena"]],["um 5 @ Bahnhof",[]],["> @lena schrieb",["@lena"]],["a=@lena",[]]]
N=[["Hallo",500,23,["max@b.example"],480],["https://x.example/ganz/lange/adresse/die/viel/laenger/ist",500,23,["max@b.example"],462],["Schau: https://x.de ok",60,23,["max@b.example"],12],["äöü👍",30,23,["max@b.example","lena@c.example"],-4]]
def frei(t,g,u,a):
    import re
    return g-sum(len(x)+2 for x in a)-len(re.sub(r"https?://\S+","x"*u,t))
for n in N: n[4]=frei(*n[:4])
s1=post("100",MA,[E],"<p>"+me+" Hallo Erika</p>","2026-12-28T06:00:00.000Z")
s2=post("101",E,[MA],"<p>"+max_+" Hallo Max</p>","2026-12-28T06:01:00.000Z",in_reply_to_id="100")
s3=post("102",MA,[E],"<p>"+me+" Geheim</p>","2026-12-28T06:02:00.000Z",in_reply_to_id="101",spoiler_text="Vorsicht",edited_at="2026-12-28T06:03:00.000Z",media_attachments=[{"id":"5","type":"image","url":"https://files.m.example/5.png","remote_url":"https://b.example/5.png","description":"Ein Baum"}])
s4=post("103",MA,[E],"<p>Öffentlich</p>","2026-12-28T06:04:00.000Z",visibility="public")
s5=post("104",L,[E,MA],"<p>"+me+" "+max_+" Zu dritt</p>","2026-12-28T06:05:00.000Z")
s6=post("105",E,[],"<p>Notiz an mich</p>","2026-12-28T06:06:00.000Z")
t=lambda x:1798437600+x*60
B=[[s1,cid("22"),{"mid":mid("100"),"from":"masto:max@b.example","at":t(0),"text":"Hallo Erika","masto_id":"100"}],
[s2,cid("22"),{"mid":mid("101"),"from":"ich","at":t(1),"text":"Hallo Max","masto_id":"101"}],
[s3,cid("22"),{"mid":mid("102"),"from":"masto:max@b.example","at":t(2),"text":"Geheim","hinweis":"Vorsicht","bearbeitet_am":t(3),"masto_id":"102","anhaenge":[{"art":"bild","url":"https://files.m.example/5.png","alt":"Ein Baum"}]}],
[s4,None,None],[s5,cid("9","22"),{"mid":mid("104"),"from":"masto:lena@c.example","at":t(5),"text":"Zu dritt","masto_id":"104"}],[s6,None,None]]
import datetime
assert datetime.datetime(2026,12,28,6,tzinfo=datetime.timezone.utc).timestamp()==1798437600
d={"hinweis":"Mastodon-Anmeldung (3f187e40, docs/MASTODON-SCHNITTSTELLE.md): beide Apps lesen diese Datei. Eigenes Konto überall erika@m.example, Kontonummer 1. eingaben: was jemand eintippt → Server und Name, null heißt abgelehnt. html: Inhalt eines Beitrags → Text (dieselben Regeln wie server/lichat_server/fediverse.py, plain). vorn: Text und die Adressen aller im Kreis samt mir → was gezeigt wird; nur führende Erwähnungen des Kreises fallen weg. fremd: Text an max@b.example → Erwähnungen, wegen denen LiChat nicht sendet. frei: Text, Grenze, Zeichen je Link, Empfänger → noch freie Zeichen, gezählt in Codepoints, jede Adresse vorn mit @ und Leerzeichen. beitraege: Status von der Schnittstelle → Gespräch und Nachricht, null heißt verworfen; ich in from steht für mich; fehlende Felder heißen: nicht vorhanden.",
"eingaben":[{"getippt":a,"server":b,"name":c} for a,b,c in P],"html":[{"html":h,"text":plain(h)} for h in H],
"vorn":[{"text":a,"kreis":b,"gezeigt":c} for a,b,c in F],"fremd":[{"text":a,"fremde":b} for a,b in X],
"frei":[dict(zip(("text","grenze","je_link","an","frei"),n)) for n in N],"beitraege":[{"status":a,"cid":b,"nachricht":c} for a,b,c in B]}
open("shared/mastodon/faelle.json","w").write(json.dumps(d,ensure_ascii=False,indent=1)+"\n")
for h in d["html"]: print(h)
print([n[4] for n in N]); print(B[0][1])
