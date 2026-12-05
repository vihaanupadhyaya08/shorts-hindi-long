import os,sys,json,math,random,subprocess,urllib.request
from PIL import Image,ImageDraw,ImageFont
TEST="--test" in sys.argv
W,H,F,K=1080,1920,24,1.5   # output size, fps, supersampling
VOICE=os.environ.get("VOICE","hi-IN-SwaraNeural")   # male: hi-IN-MadhurNeural
PLACES=["day","sunset","night"]; MOODS=["happy","shock","sad"]; ACTIONS=["stand","wave","jump","walk"]
STORY={"title":"इस शहर में पलक झपकाना मना है","scenes":[dict(zip(["text","place","mood","action"],r)) for r in [('इस शहर में पलक झपकाना मना है।', 'day', 'happy', 'wave'), ('जो झपकाता है, वो अगली सुबह गायब हो जाता है।', 'day', 'sad', 'stand'), ('सब लोग आँखें खोलकर सोते हैं।', 'night', 'happy', 'stand'), ('दुकानदार आँखों पर टेप लगाकर बैठता है।', 'day', 'happy', 'wave'), ('लेकिन आज क्लास में मैंने पलक झपका दी।', 'day', 'shock', 'stand'), ('टीचर ने धीरे से मेरी तरफ़ देखा।', 'day', 'shock', 'stand'), ('मैं बिना रुके घर की तरफ़ भागा।', 'sunset', 'shock', 'walk'), ('रास्ते में हर कोई मुझे घूर रहा था।', 'sunset', 'sad', 'walk'), ('माँ ने कहा, आज रात सोना मत।', 'sunset', 'sad', 'stand'), ('रात के तीन बजे किसी ने दरवाज़ा खटखटाया।', 'night', 'shock', 'stand'), ('बाहर मेयर खड़ा था, हाथ में मेरी फ़ोटो लिए।', 'night', 'shock', 'stand'), ('उसने कहा, डरो मत, मुझे बस एक बात पूछनी है।', 'night', 'sad', 'stand'), ('तुमने पलक झपकाई... तो तुम गायब क्यों नहीं हुए?', 'night', 'shock', 'stand'), ('तभी मेयर ने खुद आँख मारी, और मुस्कुराया।', 'night', 'happy', 'jump')]]}

def story():
    key=os.environ.get("GEMINI_API_KEY")
    if TEST or not key: return STORY
    q=("Write an original family-friendly 'In this town...' short story in natural spoken Hindi (Devanagari). "
       "22 scenes of 9 to 13 words, about 90 seconds spoken. Line 1 is a shocking rule hook. Line 2 raises the stakes. The narrator breaks the rule by line 5. Each line escalates and makes the viewer need the next one. Add a mini twist midway and a final twist that makes people rewatch or comment. Topic: "+random.choice(["school","food","sleep","phones","rain","pets","money"])+
       f'. Return JSON {{"title":str,"scenes":[{{"text":str,"place":one of {PLACES},"mood":one of {MOODS},"action":one of {ACTIONS}}}]}}')
    for attempt in range(3):
        r=urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{os.environ.get('GEMINI_MODEL','gemini-flash-latest')}:generateContent",
          data=json.dumps({"contents":[{"parts":[{"text":q}]}],"generationConfig":{"responseMimeType":"application/json"}}).encode(),
          headers={"Content-Type":"application/json","x-goog-api-key":key})
        data=json.loads(json.load(urllib.request.urlopen(r,timeout=120))["candidates"][0]["content"]["parts"][0]["text"])
        if len(data["scenes"])>=20: return data
        print("Story too short, trying again")
    sys.exit("Gemini kept returning short stories. Run again.")

def run(*a): subprocess.run(a,check=True)
def S(*v): return [int(x*K) for x in v]
def box(d,b,fill,r=12,line=6): d.rounded_rectangle(S(*b),int(r*K),fill=fill,outline=(35,30,45),width=int(line*K))
def oval(d,b,fill): d.ellipse(S(*b),fill=fill)
def poly(d,pts,fill): d.polygon([tuple(S(*p)) for p in pts],fill=fill)

SKY={"day":((70,160,245),(205,238,255)),"sunset":((105,70,160),(255,170,100)),"night":((8,10,35),(55,65,120))}
def background(place):
    top,bot=SKY[place]
    g=Image.new("RGB",(1,256))
    for y in range(256): g.putpixel((0,y),tuple(int(a+(b-a)*y/255) for a,b in zip(top,bot)))
    return g.resize((int(W*K),int(H*K)))

def town(d,place,t):
    night=place=="night"
    if night:
        for k in range(70): x,y=(k*163)%1080,(k*311)%900; r=2+(k+int(t*3))%3; oval(d,(x,y,x+r,y+r),(255,255,230))
    oval(d,(790,470,970,650),(240,240,210) if night else (255,215,75))
    if not night:
        for k in range(3):
            x=(k*430+t*35)%1400-200; y=560+k*90
            for dx,dy,r in((0,20,55),(60,0,75),(135,25,50)): oval(d,(x+dx-r,y+dy-r,x+dx+r,y+dy+r),(255,255,255))
    hill=(35,70,70) if night else (95,170,110)
    oval(d,(-350,1120,700,1900),hill); oval(d,(420,1180,1450,1950),hill)
    for k,c in enumerate([(240,110,100),(255,200,85),(100,150,230)]):
        x=40+k*360
        if night: c=tuple(v//2 for v in c)
        box(d,(x,1080,x+270,1430),c)
        poly(d,[(x-30,1095),(x+135,940),(x+300,1095)],(115,60,70))
        for wx in(40,160):
            box(d,(x+wx,1150,x+wx+70,1230),(255,230,120) if night else (180,225,250),8,5)
        box(d,(x+100,1290,x+170,1430),(120,80,55),8,5)
    d.rectangle(S(0,1425,1080,1920),fill=(45,85,60) if night else (110,190,85))
    d.rectangle(S(0,1540,1080,1700),fill=(75,75,90))
    for x in range(0,1080,180): d.rectangle(S(x+30,1612,x+120,1628),fill=(245,230,150))

def hero(d,x,g,s,t,mood,action,shirt):
    if action=="jump": lift=abs(math.sin(t*6))*110
    else: lift=math.sin(t*3)*5
    oval(d,(x-120*s,g-22*s,x+120*s,g+22*s),(40,55,50))
    g-=lift; sw=math.sin(t*10)*35*s if action=="walk" else 0
    def b(x1,y1,x2,y2,c,r=14): box(d,(x+x1*s,g+y1*s,x+x2*s,g+y2*s),c,r*s)
    b(-72+sw/s,-170,-6+sw/s,0,(55,65,105)); b(6-sw/s,-170,72-sw/s,0,(55,65,105))
    b(-85,-370,85,-165,shirt)
    b(-142,-365,-90,-190,(250,205,80))
    if action=="wave":
        a=math.sin(t*12)*20; b(90+a/3,-510,142+a/3,-345,(250,205,80))
    else: b(90,-365,142,-190,(250,205,80))
    b(-105,-560,105,-368,(255,215,90),40)
    b(-112,-590,112,-520,(85,50,40),30)
    blink=(t%2.5)<.12
    for ex in(-42,42):
        r=22 if mood=="shock" else 15
        oval(d,(x+(ex-r)*s,g+(-485-(3 if blink else r))*s,x+(ex+r)*s,g+(-485+(3 if blink else r))*s),(30,25,35))
    if mood=="shock": oval(d,(x-22*s,g-445*s,x+22*s,g-395*s),(90,30,40))
    else:
        arc=(0,180) if mood=="happy" else (180,360)
        d.arc(S(x-45*s,g-460*s,x+45*s,g-405*s),*arc,fill=(30,25,35),width=int(9*s*K))

def font(n):
    for p in["/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf","/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"]:
        if os.path.exists(p): return ImageFont.truetype(p,int(n*K),layout_engine=ImageFont.Layout.RAQM)
    sys.exit("No Hindi font found")

def caption(d,text,t):
    f=font(66*min(1,.8+t*1.5)); lines=[""]
    for w in text.split():
        c=(lines[-1]+" "+w).strip()
        if d.textlength(c,font=f)>900*K and lines[-1]: lines.append(w)
        else: lines[-1]=c
    box(d,(50,170,1030,230+len(lines)*105),(30,25,55),40,8)
    for i,l in enumerate(lines):
        d.text(S(540,252+i*105),l,font=f,anchor="mm",fill=(255,230,80) if i%2 else (255,255,255))

def render(sc,t,p,bg):
    im=bg.copy(); d=ImageDraw.Draw(im); place=sc.get("place","day"); town(d,place,t)
    x=400+(p*180-90 if sc.get("action")=="walk" else 0)
    hero(d,x,1640,1.15,t,sc.get("mood","happy"),sc.get("action","stand"),(225,70,85))
    hero(d,830,1580,.8,t+1,"happy","stand",(70,130,220))
    z=1+.09*p; w,h=im.width/z,im.height/z; cx,cy=im.width/2,im.height*.68
    l,u=cx-w/2,cy-h*.68
    im=im.resize((W,H),Image.BILINEAR,box=(l,u,l+w,u+h))
    ov=Image.new("RGB",(int(W*K),int(H*K))); ov.paste(im.resize(ov.size,Image.NEAREST))
    caption(ImageDraw.Draw(ov),sc["text"],t)
    return ov.resize((W,H),Image.LANCZOS)

def main():
    data=story(); os.makedirs("out",exist_ok=True); parts=[]
    for n,sc in enumerate(data["scenes"]):
        a,v=f"out/{n}.mp3",f"out/{n}.mp4"
        if TEST: run("ffmpeg","-y","-loglevel","error","-f","lavfi","-i","anullsrc=r=24000:cl=mono","-t","2.6",a)
        else: run("edge-tts","--voice",VOICE,"--rate=+8%","--text",sc["text"],"--write-media",a)
        dur=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",a]))+.3
        N=math.ceil(dur*F); bg=background(sc.get("place","day") if sc.get("place") in SKY else "day")
        if sc.get("place") not in SKY: sc["place"]="day"
        p=subprocess.Popen(["ffmpeg","-y","-loglevel","error","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}","-r",str(F),"-i","-","-i",a,"-af","apad","-shortest","-c:v","libx264","-preset","veryfast","-pix_fmt","yuv420p","-c:a","aac","-ar","44100","-ac","2",v],stdin=subprocess.PIPE)
        for i in range(N): p.stdin.write(render(sc,i/F,i/N,bg).tobytes())
        p.stdin.close()
        if p.wait(): sys.exit("ffmpeg failed")
        parts.append(f"file '{n}.mp4'")
    open("out/list.txt","w").write("\n".join(parts))
    run("ffmpeg","-y","-loglevel","error","-f","concat","-i","out/list.txt","-c","copy","out/joined.mp4")
    tune="0.4*sin(2*PI*t*(262*eq(mod(floor(t*3),4),0)+330*eq(mod(floor(t*3),4),1)+392*eq(mod(floor(t*3),4),2)+330*eq(mod(floor(t*3),4),3)))*exp(-6*mod(t,1/3))"
    run("ffmpeg","-y","-loglevel","error","-i","out/joined.mp4","-f","lavfi","-i",f"aevalsrc='{tune}':s=44100","-filter_complex","[1:a]volume=0.12[m];[0:a][m]amix=inputs=2:duration=first:normalize=0[a]","-map","0:v","-map","[a]","-c:v","copy","-c:a","aac","out/final.mp4")
    open("out/title.txt","w",encoding="utf-8").write(data["title"]); print("Done:",data["title"])
main()
