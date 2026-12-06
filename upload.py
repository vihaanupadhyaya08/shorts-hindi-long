import os,json,urllib.request,urllib.parse,urllib.error,re
def send(url,data,headers,method="POST"):
    try:
        return urllib.request.urlopen(urllib.request.Request(url,data=data,headers=headers,method=method),timeout=300)
    except urllib.error.HTTPError as e:
        print("YouTube said:",e.read().decode("utf-8","replace")[:1500]); raise
tok=json.load(send("https://oauth2.googleapis.com/token",urllib.parse.urlencode({
 "client_id":os.environ["YT_CLIENT_ID"],"client_secret":os.environ["YT_CLIENT_SECRET"],
 "refresh_token":os.environ["YT_REFRESH_TOKEN"],"grant_type":"refresh_token"}).encode(),{}))["access_token"]
def clean(t): return re.sub(r"[<>\x00-\x08\x0b-\x1f]","",t).strip()
title=clean(open("out/title.txt",encoding="utf-8").read()).replace("\n"," ")
title=(title[:80].rstrip()+" #shorts") if title else "Shorts #shorts"
desc=clean(open("out/description.txt",encoding="utf-8").read())
while len(desc.encode("utf-8"))>4500: desc=desc[:-100]
video=open("out/final.mp4","rb").read()
meta={"snippet":{"title":title,"description":desc,"categoryId":"24"},
      "status":{"privacyStatus":"private","selfDeclaredMadeForKids":os.environ.get("MADE_FOR_KIDS","false")=="true"}}
start=send("https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",json.dumps(meta).encode(),
 {"Authorization":"Bearer "+tok,"Content-Type":"application/json; charset=UTF-8","X-Upload-Content-Type":"video/mp4","X-Upload-Content-Length":str(len(video))})
res=json.load(send(start.headers["Location"],video,{"Authorization":"Bearer "+tok,"Content-Type":"video/mp4"},"PUT"))
print("Uploaded (private): https://youtu.be/"+res["id"])
