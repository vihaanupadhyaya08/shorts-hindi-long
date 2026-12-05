import os,json,urllib.request,urllib.parse
def send(url,data,headers,method="POST"):
    return urllib.request.urlopen(urllib.request.Request(url,data=data,headers=headers,method=method),timeout=300)
tok=json.load(send("https://oauth2.googleapis.com/token",urllib.parse.urlencode({
 "client_id":os.environ["YT_CLIENT_ID"],"client_secret":os.environ["YT_CLIENT_SECRET"],
 "refresh_token":os.environ["YT_REFRESH_TOKEN"],"grant_type":"refresh_token"}).encode(),{}))["access_token"]
title=open("out/title.txt",encoding="utf-8").read().strip()[:90]
video=open("out/final.mp4","rb").read()
meta={"snippet":{"title":title+" #shorts","description":open("out/description.txt",encoding="utf-8").read().replace("<","").replace(">","")[:4500],"categoryId":"1"},
      "status":{"privacyStatus":"private","selfDeclaredMadeForKids":os.environ.get("MADE_FOR_KIDS","false")=="true"}}
start=send("https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",json.dumps(meta).encode(),
 {"Authorization":"Bearer "+tok,"Content-Type":"application/json; charset=UTF-8","X-Upload-Content-Type":"video/mp4","X-Upload-Content-Length":str(len(video))})
res=json.load(send(start.headers["Location"],video,{"Authorization":"Bearer "+tok,"Content-Type":"video/mp4"},"PUT"))
print("Uploaded (private): https://youtu.be/"+res["id"])
