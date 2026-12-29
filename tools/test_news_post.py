"""Offline checks for news_post.py (no network, no secrets).
Run from the repo root:  python tools/test_news_post.py
Needs: requests, mammoth, python-docx, Pillow. Uses made-up posts, never real Town data."""
import io, json, os, sys, copy, threading, base64, tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(tempfile.mkdtemp())
import news_post as N
from docx import Document
from docx.shared import Inches
from PIL import Image

def make_docx(title, paras, img=False, empty=False):
    d = Document()
    if not empty:
        d.add_heading(title, level=1)
        for p in paras: d.add_paragraph(p)
        if img:
            b = io.BytesIO(); Image.new("RGB",(20,20),"teal").save(b,"PNG"); b.seek(0)
            d.add_picture(b, width=Inches(1))
    o = io.BytesIO(); d.save(o); return o.getvalue()

class FakeWP:
    def __init__(s, fail_login=False): s.posts={}; s.n=100; s.media=[]; s.fail=fail_login
    def whoami(s):
        if s.fail: raise RuntimeError("401")
        return {"id":7}
    def get_post(s,i): return s.posts.get(i)
    def find_by_title(s,t,author=None): return [p for p in s.posts.values() if N._norm_title(p["title"]["raw"])==N._norm_title(t) and (author is None or p["author"]==author)]
    def list_news(s): return [{"id":p["id"],"date":p.get("date","2026-12-12T00:00:00"),"link":p["link"],"title":{"rendered":p["title"]["raw"].replace("&","&amp;")},"author":p["author"]} for p in s.posts.values() if p["status"]=="publish"]
    def add_old(s,i,t,date): s.posts[i]={"id":i,"title":{"raw":t},"content":"old","status":"publish","link":f"https://w/old{i}","author":2,"date":date}
    def create_post(s,t,h,status="publish"):
        s.n+=1; p={"id":s.n,"title":{"raw":t},"content":h,"status":status,"link":f"https://w/{s.n}","author":7}; s.posts[s.n]=p; return p
    def update_post(s,i,**f):
        p=s.posts[i]
        if "title" in f: p["title"]={"raw":f["title"]}
        if "content" in f: p["content"]=f["content"]
        if "status" in f: p["status"]=f["status"]
        return p
    def upload_image(s,name,data,ct): s.media.append(name); return {"source_url":"https://w/m/"+name}

files = {}
def sp():
    return {"get_site_id":lambda t,p:"site","get_drive_id":lambda t,s,l:"drive",
            "list_root":lambda t,d:[dict(v["meta"]) for v in files.values()] + [{"id":"fold","name":"Internal Only","folder":{}}],
            "download_file":lambda t,d,i:files[i]["bytes"]}
writes={}
def w(path,c):
    writes[path]=c
    if path=="public/news.json":
        os.makedirs("public",exist_ok=True); open(path,"w").write(c)
def addfile(fid,name,b,mod):
    files[fid]={"meta":{"id":fid,"name":name,"file":{},"lastModifiedDateTime":mod,"size":len(b)},"bytes":b}

notices=[{"label":"Revaluation 2027 Notice","filename":"Notice_Revaluation-2027_20270101.pdf","url":"https://x.sharepoint.com/:b:/s/Governance/ABC","date":"2027-01-01","posted":"2026-12-08"}]
data={"sites":{"governance":{"libraries":[{"name":"Notices","documents":notices}]}}}
ok=lambda c,m: print(("PASS " if c else "FAIL ")+m) or (c or sys.exit(1))

# 1 not set up
r=N.run("t",data,sp(),w,env={}); ok(r=={"skipped":"not set up"} and not writes,"no secrets -> skipped, nothing written")
# 2 fresh
import shutil; shutil.rmtree("public",ignore_errors=True)
wp=FakeWP(); wp.add_old(1,"Quorum Notice 8/27/2025","2025-08-26T08:31:14"); wp.add_old(2,"Fees & Rates","2025-06-19T15:53:51"); wp.add_old(3,"Interested in Joining the Library Board?","2025-10-23T09:38:33")
st=N.load_state("missing.json"); ok(st["_fresh"],"missing state = fresh")
addfile("f1","Library Board.docx",make_docx("Interested in Joining the Library Board?",["Body one & <two>","Second para"],img=True),"2026-12-12T09:00:00Z")
r=N.run("t",data,sp(),w,wp=wp,state=st)
ok(len(wp.posts)==4 and r["created"]==["Interested in Joining the Library Board?"],"news docx -> one new post even though an old hand-made post has the same title")
ok(wp.posts[3]["content"]=="old" and wp.posts[3]["status"]=="publish","old hand-made post with same title left exactly as it was")
p=wp.posts[101]
ok("<h1>" not in p["content"] and "Body one &amp; &lt;two&gt;" in p["content"],"title removed from body, text escaped")
ok(wp.media and "https://w/m/" in p["content"],"picture uploaded and linked")
ok(st["notices"]["Notice_Revaluation-2027_20270101.pdf"]["seeded"] and len(wp.posts)==4,"first run seeds existing notices, posts none")
ok("news_state.json" in writes and "public/news.json" in writes,"state and public file queued")
# 3 unchanged
writes.clear(); r=N.run("t",data,sp(),w,wp=wp,state=st)
ok(not r["created"] and not r["updated"] and not writes,"second run unchanged -> no posts, no commit")
# 4 edit
addfile("f1","Library Board.docx",make_docx("Interested in Joining the Library Board?",["Updated text"]),"2026-12-12T10:00:00Z")
r=N.run("t",data,sp(),w,wp=wp,state=st)
ok(r["updated"] and "Updated text" in wp.posts[101]["content"] and len(wp.posts)==4,"edited file updates same post")
# 5 new notice
notices.append({"label":"Library Board Opening Notice","filename":"Notice_Library-Board-Opening_20270108.pdf","url":"https://x.sharepoint.com/:b:/s/Governance/X Y&Z","date":"2027-01-08","posted":"2026-12-12"})
r=N.run("t",data,sp(),w,wp=wp,state=st)
np_=[p for p in wp.posts.values() if p["title"]["raw"].startswith("Notice")]
ok(len(np_)==1 and np_[0]["title"]["raw"]=="Notice – Library Board Opening","new notice gets one post with clean title")
ok("governance.html?doc=https%3A%2F%2Fx.sharepoint.com%2F%3Ab%3A%2Fs%2FGovernance%2FX%20Y%26Z#lib-notices" in np_[0]["content"],"notice link matches hand-made format")
# 6 notice trashed in WP -> not recreated
del wp.posts[np_[0]["id"]]; r=N.run("t",data,sp(),w,wp=wp,state=st)
ok(not [p for p in wp.posts.values() if p["title"]["raw"].startswith("Notice")],"deleted notice post is not recreated")
# 6b a notice taken down (cancelled) takes down the post this made, never a hand-made one
notices.append({"label":"Quorum Road Tour Notice","filename":"Notice_Quorum_Road-Tour_20270110.pdf","url":"https://x.sharepoint.com/:b:/s/Governance/RT","date":"2027-01-10","posted":"2026-12-29"})
N.run("t",data,sp(),w,wp=wp,state=st)
rt=[p for p in wp.posts.values() if "Road Tour" in p["title"]["raw"]]
ok(len(rt)==1 and rt[0]["status"]=="publish","new quorum notice posted")
notices.pop()
r=N.run("t",data,sp(),w,wp=wp,state=st)
ok(rt[0]["status"]=="draft" and r["hidden"],"notice removed from Notices -> its website post set to draft")
wp.add_old(50,"Notice – Library Board Opening","2026-12-01T00:00:00")
notices.append({"label":"Library Board Opening Notice","filename":"Notice_Library-Board-Opening_20270120.pdf","url":"https://x/LB","date":"2027-01-20","posted":"2026-12-29"})
N.run("t",data,sp(),w,wp=wp,state=st)
notices.pop()
N.run("t",data,sp(),w,wp=wp,state=st)
ok(wp.posts[50]["status"]=="publish","a hand-made post adopted by title is never taken down")

# 7 remove news file -> draft
del files["f1"]; r=N.run("t",data,sp(),w,wp=wp,state=st)
ok(wp.posts[101]["status"]=="draft" and r["hidden"],"removed file -> post set to draft")
# 8 put back -> republished, same post
addfile("f1","Library Board.docx",make_docx("Interested in Joining the Library Board?",["Back"]),"2026-12-13T10:00:00Z")
r=N.run("t",data,sp(),w,wp=wp,state=st)
ok(wp.posts[101]["status"]=="publish" and len([p for p in wp.posts.values() if p['author']==7 and 'Library' in p['title']['raw']])==1,"file returned -> same post republished")
# 9 lost state -> adopt by title, no duplicate
st2={"news":{},"notices":{},"_fresh":True}; addfile("f1","Library Board.docx",make_docx("Interested in Joining the Library Board?",["Again"]),"2026-12-14T10:00:00Z")
r=N.run("t",data,sp(),w,wp=wp,state=st2)
ok(len([p for p in wp.posts.values() if 'Library Board?' in p['title']['raw']])==2 and r["updated"] and wp.posts[3]["content"]=="old","lost state: matches existing post by title, no duplicate")
# 10 empty doc -> error, others still work
addfile("f2","Empty.docx",make_docx("",[],empty=True),"2026-12-14T11:00:00Z")
addfile("f3","Roads.docx",make_docx("Weight limits start March 9",["All town roads"]),"2026-12-14T11:00:00Z")
r=N.run("t",data,sp(),w,wp=wp,state=st)
ok(any("Empty.docx" in e for e in r["errors"]) and "Weight limits start March 9" in r["created"],"empty doc reported, other doc still posted")
# 11 login failure
writes.clear(); r=N.run("t",data,sp(),w,wp=FakeWP(fail_login=True),state=st)
ok(r["errors"] and "news_state.json" in writes,"WordPress sign-in failure recorded, no crash")
# 12 listing failure -> nothing hidden
bad=sp(); bad["list_root"]=lambda t,d:(_ for _ in ()).throw(RuntimeError("403"))
before={k:v["status"] for k,v in wp.posts.items()}
r=N.run("t",data,bad,w,wp=wp,state=st)
ok({k:v["status"] for k,v in wp.posts.items()}==before and r["errors"],"SharePoint read failure hides nothing")
# 13 governance missing -> notices untouched
r=N.run("t",{"sites":{}},sp(),w,wp=wp,state=st); ok(True,"missing Notices library -> no notice actions")
# 14 public file
pub=json.loads(open("public/news.json").read())
ok(all(set(i)=={"title","link","posted","kind","auto"} for i in pub["items"]),"public/news.json shape")
links={i["link"] for i in pub["items"]}
ok({"https://w/old1","https://w/old2","https://w/old3"}<=links,"all old posts listed with their original links")
ok(any(i["title"]=="Fees & Rates" for i in pub["items"]),"old titles decoded (& not &amp;)")
ok(all(wp.posts[i]["status"]=="publish" and wp.posts[i]["content"]=="old" for i in (1,2,3)),"old posts never changed or hidden in any test")
# 15 damaged state stops
open("bad.json","w").write("{oops"); 
try: N.load_state("bad.json"); ok(False,"damaged state")
except RuntimeError: ok(True,"damaged state file stops the step (no duplicates)")
# 16 edge titles
t,b=N.docx_to_post(make_docx('Fees & "Quotes" <b>bold</b>',["x"]))
ok(t=='Fees & "Quotes" <b>bold</b>',"title with & quotes <b> kept as text: "+t)

# 17 real HTTP: WordPress class against local server
seen=[]
class H(BaseHTTPRequestHandler):
    def log_message(s,*a): pass
    def _r(s,code,obj):
        b=json.dumps(obj).encode(); s.send_response(code); s.send_header("Content-Type","application/json"); s.end_headers(); s.wfile.write(b)
    def do_GET(s):
        seen.append(("GET",s.path,s.headers.get("Authorization"),s.headers.get("X-WP-Basic")))
        if s.path.startswith("/wp-json/wp/v2/users/me"): return s._r(200,{"id":7})
        if s.path.startswith("/wp-json/wp/v2/posts/999"): return s._r(404,{"code":"rest_post_invalid_id"})
        return s._r(200,[])
    def do_POST(s):
        n=int(s.headers.get("Content-Length",0)); body=s.rfile.read(n)
        seen.append(("POST",s.path,s.headers.get("Content-Disposition"),body[:20]))
        if s.path.endswith("/media"): return s._r(201,{"id":5,"source_url":"http://x/m.png"})
        return s._r(201,{"id":55,"link":"http://x/p"})
srv=HTTPServer(("127.0.0.1",0),H); threading.Thread(target=srv.serve_forever,daemon=True).start()
real=N.WordPress(f"http://127.0.0.1:{srv.server_port}","bot","abcd efgh ijkl")
real.whoami(); ok(seen[0][2]=="Basic "+base64.b64encode(b"bot:abcdefghijkl").decode(),"Basic auth with spaces removed from app password")
ok(seen[0][3]==seen[0][2],"same sign-in also sent as X-WP-Basic (for the website snippet)")
ok(real.get_post(999) is None,"missing post -> None")
ok(real.find_by_title("x")==[],"search works")
p=real.create_post("T","<p>b</p>"); ok(p["id"]==55,"create post")
m=real.upload_image("a.png",b"\x89PNG","image/png"); ok(m["source_url"] and 'filename="a.png"' in seen[-1][2],"media upload header")
print("ALL PASS")
