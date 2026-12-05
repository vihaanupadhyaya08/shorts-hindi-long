import os,sys,json,math,random,subprocess,urllib.request
from PIL import Image,ImageDraw,ImageFont
TEST="--test" in sys.argv
W,H,F,K=1080,1920,24,1.5   # output size, fps, supersampling
VOICE=os.environ.get("VOICE","hi-IN-SwaraNeural")   # male: hi-IN-MadhurNeural
MOODS=["happy","shock","sad","angry","scared","laugh"]
FEMALE=["Kore","Aoede","Leda","Zephyr"]; MALE=["Puck","Charon","Fenrir","Orus"]
TAGS={"happy":"<cheerfully>","shock":"<gasp> <shocked>","sad":"<sadly>","angry":"<angrily>","scared":"<nervously>","laugh":"<laughs>"}
EDGE={"happy":(8,4),"shock":(15,14),"sad":(-14,-8),"angry":(12,-4),"scared":(10,10),"laugh":(10,8)}; ACTIONS=["stand","wave","jump","walk"]
STORY={"title":"इस शहर में पलक झपकाना मना है","scenes":[dict(zip(["text","place","mood","action"],r)) for r in [('इस शहर में पलक झपकाना मना है।', 'day', 'happy', 'wave'), ('जो झपकाता है, वो अगली सुबह गायब हो जाता है।', 'day', 'sad', 'stand'), ('सब लोग आँखें खोलकर सोते हैं।', 'night', 'happy', 'stand'), ('दुकानदार आँखों पर टेप लगाकर बैठता है।', 'day', 'happy', 'wave'), ('लेकिन आज क्लास में मैंने पलक झपका दी।', 'day', 'shock', 'stand'), ('टीचर ने धीरे से मेरी तरफ़ देखा।', 'day', 'shock', 'stand'), ('मैं बिना रुके घर की तरफ़ भागा।', 'sunset', 'shock', 'walk'), ('रास्ते में हर कोई मुझे घूर रहा था।', 'sunset', 'sad', 'walk'), ('माँ ने कहा, आज रात सोना मत।', 'sunset', 'sad', 'stand'), ('रात के तीन बजे किसी ने दरवाज़ा खटखटाया।', 'night', 'shock', 'stand'), ('बाहर मेयर खड़ा था, हाथ में मेरी फ़ोटो लिए।', 'night', 'shock', 'stand'), ('उसने कहा, डरो मत, मुझे बस एक बात पूछनी है।', 'night', 'sad', 'stand'), ('तुमने पलक झपकाई... तो तुम गायब क्यों नहीं हुए?', 'night', 'shock', 'stand'), ('तभी मेयर ने खुद आँख मारी, और मुस्कुराया।', 'night', 'happy', 'jump')]]}

def R(c,*p): return {"type":"rect","points":p,"color":c}
def O(c,*p): return {"type":"oval","points":p,"color":c}
def T(c,*p): return {"type":"poly","points":p,"color":c}
houses=[v for k,c in enumerate(["#ee6e64","#ffc855","#6496e6"]) for v in(R(c,40+k*360,1080,310+k*360,1430),T("#733c46",10+k*360,1095,175+k*360,940,340+k*360,1095),R("#785037",140+k*360,1290,210+k*360,1430))]
STORY["backgrounds"]={
 "day":{"sky":["#46a0f5","#cdeeff"],"ground":"#6ebe55","shapes":[O("#ffd74b",790,600,970,780)]+houses},
 "sunset":{"sky":["#6946a0","#ffaa64"],"ground":"#5a9650","shapes":[O("#ffcc55",400,900,700,1200)]+houses},
 "night":{"sky":["#080a23","#374178"],"ground":"#2d553c","shapes":[O("#f0f0d2",790,600,970,780)]+houses},
 "class":{"sky":["#f5e1be","#ebd2aa"],"ground":"#a06e4b","shapes":[R("#28553c",140,650,940,1100),R("#ffffff",230,760,650,780),R("#ffffff",230,850,780,870),R("#8c5a37",60,1250,400,1330),R("#8c5a37",680,1250,1020,1330)]}}
STORY["characters"]={"me":{"kind":"human","gender":"female","hairstyle":"long"},"mayor":{"gender":"male","kind":"human","hat":"tophat","shirt":"#333344","glasses":True},"teacher":{"gender":"female","kind":"human","hairstyle":"bun","shirt":"#8e55b0","glasses":True}}
for n,sc in enumerate(STORY["scenes"]):
    sc["cast"]=["me"]
    if n in(4,5): sc["place"]="class"; sc["cast"]=["me","teacher"]
    if n>=10: sc["cast"]=["mayor","me"]
    sc["speaker"]=sc["cast"][0]; sc["reaction"]="scared"; sc["shake"]=n in(4,9,13)
    if n in(5,9): sc["mood"]="angry"

def story():
    key=os.environ.get("GEMINI_API_KEY")
    if TEST: return STORY
    if not key: sys.exit("GEMINI_API_KEY is missing. Add it under Settings > Secrets and variables > Actions.")
    q=("Write an original family-friendly 'In this town...' short story in natural spoken Hindi (Devanagari). "
       "22 scenes of 9 to 13 words, about 90 seconds spoken. Line 1 is a shocking rule hook under 9 words. Use everyday spoken Hindi with commas for natural pauses. The last line asks viewers a question. The narrator breaks the rule by line 5. Escalate every line, add a midway twist and a surprising final twist. Topic: "
       +random.choice(["school","food","sleep","phones","rain","pets","money","hospital","space","jungle","sea","festival","trains","dreams","robots"])
       +f". Make it completely different from common ideas. Unique seed {random.randint(1,10**9)}. The rule must involve {random.choice(['time','colors','shadows','names','mirrors','laughing','numbers','weather','doors','memory','height','silence'])} and the lead is a {random.choice(['girl','boy','grandmother','shopkeeper','new teacher','delivery man','young woman'])}."
       +" ALSO design the art for THIS story. Invent 5 to 8 different backgrounds matching the locations, and 3 to 6 characters. "
       "Canvas is 1080 wide, 1920 tall. Ground starts at y=1420; characters stand around y=1640. Caption covers y<550. "
       "Each background needs 12 to 30 shapes drawn back to front, mostly between y=550 and y=1500, detailed and recognisable. "
       "Shape format: {type:'rect'|'oval'|'poly', points:[x1,y1,x2,y2,...], color:'#rrggbb'}. rect and oval use 4 numbers, poly 6 or more. "
       "Colors are #rrggbb. Also write a catchy honest Hindi title under 70 characters, a 2 line Hindi description about this story, and 6 relevant hashtags. Return only JSON: {title, description, hashtags:[strings], backgrounds:{name:{sky:[topcolor,bottomcolor],ground:color,shapes:[...]}}, "
       f"characters:{{name:{{gender:male or female,kind:one of {KINDS},skin,shirt,pants,hair,hairstyle:one of {HAIR},hat:one of {HATS},glasses:bool,size:0.5 to 1.2}}}}, "
       f"scenes:[{{text,speaker:name of the character saying it (the narrator for narration; use dialogue lines often and give at least one male and one female character),reaction:mood of the listener,shake:true only on a big shocking moment,place:background name,cast:[1 or 2 character names, speaker first],mood:one of {MOODS},action:one of {ACTIONS}}}]}}. First character is the narrator.")
    for attempt in range(3):
        r=urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{os.environ.get('GEMINI_MODEL','gemini-flash-latest')}:generateContent",
          data=json.dumps({"contents":[{"parts":[{"text":q}]}],"generationConfig":{"responseMimeType":"application/json"}}).encode(),
          headers={"Content-Type":"application/json","x-goog-api-key":key})
        data=json.loads(json.load(urllib.request.urlopen(r,timeout=300))["candidates"][0]["content"]["parts"][0]["text"])
        if len(data["scenes"])>=20 and data.get("backgrounds") and data.get("characters"): return data
        print("Story or art incomplete, trying again")
    sys.exit("Gemini kept returning incomplete stories. Run again.")

def run(*a): subprocess.run(a,check=True)
def S(*v): return [int(x*K) for x in v]
def box(d,b,fill,r=12,line=6): d.rounded_rectangle(S(*b),int(r*K),fill=fill,outline=(35,30,45),width=int(line*K))
def oval(d,b,fill): d.ellipse(S(*b),fill=fill)
def poly(d,pts,fill): d.polygon([tuple(S(*p)) for p in pts],fill=fill)

KINDS=["human","robot","cat","alien","ghost"]; HAIR=["short","long","spiky","bun","bald"]; HATS=["none","cap","crown","tophat","police","chef"]
def col(v,default):
    try:
        v=str(v).lstrip("#")
        if len(v)!=6: return default
        return tuple(int(v[i:i+2],16) for i in(0,2,4))
    except ValueError: return default

def background(b):
    sky=b.get("sky") or []
    top=col(sky[0] if sky else "",(70,160,245)); bot=col(sky[-1] if sky else "",(205,238,255))
    g=Image.new("RGB",(1,256))
    for y in range(256): g.putpixel((0,y),tuple(int(p+(q-p)*y/255) for p,q in zip(top,bot)))
    im=g.resize((int(W*K),int(H*K))); d=ImageDraw.Draw(im)
    d.rectangle(S(0,1420,1080,1920),fill=col(b.get("ground"),(110,190,85)))
    for sh in b.get("shapes",[])[:60]:
        try:
            p=[max(-500,min(2400,float(v))) for v in sh["points"]]; c=col(sh.get("color"),(150,150,150))
            if sh["type"]=="poly":
                if len(p)>=6: d.polygon(S(*p[:len(p)//2*2]),fill=c)
                continue
            r=[min(p[0],p[2]),min(p[1],p[3]),max(p[0],p[2]),max(p[1],p[3])]
            if sh["type"]=="oval": d.ellipse(S(*r),fill=c)
            else: d.rectangle(S(*r),fill=c,outline=(35,30,45),width=4)
        except (KeyError,TypeError,ValueError,IndexError): pass
    return im

def hero(d,x,g,s,t,mood,action,c):
    kind=c.get("kind","human"); skin=col(c.get("skin"),(255,215,90)); shirt=col(c.get("shirt"),(225,70,85))
    pants=col(c.get("pants"),(55,65,105)); hair=col(c.get("hair"),(85,50,40))
    if mood=="scared": x+=math.sin(t*45)*7
    talk=mood=="laugh"
    if talk: g-=abs(math.sin(t*14))*18
    lift=abs(math.sin(t*6))*110 if action=="jump" else math.sin(t*3)*5
    if kind=="ghost": lift=60+math.sin(t*3)*25
    d.ellipse(S(x-120*s,g-22*s,x+120*s,g+22*s),fill=(40,55,50))
    g-=lift; sw=math.sin(t*10)*35 if action=="walk" else 0
    def P(*v): return S(*[(x+n*s) if i%2==0 else (g+n*s) for i,n in enumerate(v)])
    def b(x1,y1,x2,y2,f,r=14): box(d,(x+x1*s,g+y1*s,x+x2*s,g+y2*s),f,r*s)
    ink=(30,25,35)
    if kind=="ghost":
        d.polygon(P(-100,-420,100,-420,125,0,60,-50,0,0,-60,-50,-125,0),fill=skin)
    else:
        b(-72+sw,-170,-6+sw,0,pants); b(6-sw,-170,72-sw,0,pants)
        b(-85,-370,85,-165,shirt); b(-142,-365,-90,-190,skin)
        if action=="wave":
            a=math.sin(t*12)*7; b(90+a,-510,142+a,-345,skin)
        else: b(90,-365,142,-190,skin)
    if kind=="cat":
        for m in(-1,1): d.polygon(P(m*105,-515,m*90,-640,m*25,-555),fill=skin,outline=ink)
        d.line(P(75,-200,185,-230,175,-330),fill=skin,width=int(28*s*K),joint="curve")
    if kind=="robot":
        d.line(P(0,-560,0,-640),fill=ink,width=int(10*s*K)); d.ellipse(P(-22,-665,22,-621),fill=(255,60,60))
    if kind=="alien":
        for m in(-1,1):
            d.line(P(m*50,-550,m*95,-640),fill=skin,width=int(12*s*K)); d.ellipse(P(m*95-20,-660,m*95+20,-620),fill=skin)
    b(-105,-560,105,-368,skin,12 if kind=="robot" else 55 if kind in("alien","ghost") else 40)
    if kind=="human":
        h=c.get("hairstyle","short")
        if h=="long": b(-128,-545,-90,-340,hair,18); b(90,-545,128,-340,hair,18)
        if h in("short","long","bun"): b(-112,-590,112,-525,hair,30)
        if h=="bun": d.ellipse(P(-45,-650,45,-570),fill=hair)
        if h=="spiky": d.polygon(P(-110,-540,-115,-630,-60,-580,-30,-650,10,-585,55,-645,70,-575,120,-615,110,-540),fill=hair)
    hat=c.get("hat","none")
    if hat=="cap": b(-110,-615,110,-540,shirt,30); b(40,-565,170,-535,shirt,10)
    if hat=="crown": d.polygon(P(-90,-550,-100,-665,-45,-600,0,-680,45,-600,100,-665,90,-550),fill=(255,205,40),outline=ink)
    if hat=="tophat": b(-70,-700,70,-555,(35,35,45),6); b(-120,-575,120,-545,(35,35,45),6)
    if hat=="police": b(-100,-625,100,-545,(35,55,120),25); d.ellipse(P(-18,-605,18,-570),fill=(255,205,40))
    if hat=="chef": b(-80,-680,80,-545,(255,255,255),35)
    blink=(t%2.5)<.12
    for ex in(-42,42):
        r=22 if mood=="shock" else 30 if kind=="alien" else 15
        h=3 if blink else r
        d.ellipse(P(ex-r,-480-h,ex+r,-480+h),fill=(70,230,255) if kind=="robot" else ink)
        if c.get("glasses"): d.ellipse(P(ex-38,-515,ex+38,-445),outline=ink,width=int(8*s*K))
    if kind=="cat":
        for m in(-1,1):
            for dy in(-8,18): d.line(P(m*40,-430,m*140,-430+dy),fill=ink,width=int(4*s*K))
    if mood=="angry":
        for m in(-1,1): d.line(P(m*75,-535,m*18,-505),fill=ink,width=int(11*s*K))
    if mood=="scared": d.ellipse(P(82,-520,106,-475),fill=(110,200,255))
    if mood in("shock","scared"): d.ellipse(P(-22,-440,22,-390),fill=(90,30,40))
    elif mood=="laugh": d.pieslice(P(-48,-465,48,-385),0,180,fill=(90,30,40))
    elif mood=="angry": d.arc(P(-45,-430,45,-385),180,360,fill=ink,width=int(9*s*K))
    else: d.arc(P(-45,-455,45,-400),*((0,180) if mood=="happy" else (180,360)),fill=ink,width=int(9*s*K))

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

def render(sc,t,p,bg,chars):
    im=bg.copy(); d=ImageDraw.Draw(im)
    order=[sc.get("speaker")]+list(sc.get("cast",[]))
    cast=[chars[n] for n in dict.fromkeys(order) if n in chars][:2] or list(chars.values())[:1] or [{}]
    mood,action=sc.get("mood","happy"),sc.get("action","stand")
    def size(c):
        try: return max(.5,min(1.2,float(c.get("size",1))))
        except (TypeError,ValueError): return 1
    if len(cast)>1: hero(d,805,1580,.8*size(cast[1]),t+1,sc.get("reaction","shock"),"jump" if sc.get("shake") and t<.7 else "stand",cast[1])
    x=(370 if len(cast)>1 else 540)+(p*180-90 if action=="walk" else 0)
    hero(d,x,1650,1.15*size(cast[0]),t,mood,action,cast[0])
    if sc.get("shake") and t<.7:
        j=int(22*K*(1-t/.7)); im=im.transform(im.size,Image.AFFINE,(1,0,math.sin(t*80)*j,0,1,math.cos(t*65)*j))
    z=1+.09*p; w,h=im.width/z,im.height/z; cx,cy=im.width/2,im.height*.68
    l,u=cx-w/2,cy-h*.68
    im=im.resize((W,H),Image.BILINEAR,box=(l,u,l+w,u+h))
    ov=Image.new("RGB",(int(W*K),int(H*K))); ov.paste(im.resize(ov.size,Image.NEAREST))
    caption(ImageDraw.Draw(ov),sc["text"],t)
    return ov.resize((W,H),Image.LANCZOS)

def gender(c): return "female" if str(c.get("gender","")).lower()=="female" else "male"

def seconds(p):
    return float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",p]))

def speak(lines,voice):
    import base64,io,wave
    model=os.environ.get("TTS_MODEL","gemini-3.8-flash-tts")
    r=urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
      data=json.dumps({"contents":[{"parts":[{"text":" <long pause>\n\n".join(lines)}]}],"generationConfig":{"responseModalities":["AUDIO"],
        "speechConfig":{"voiceConfig":{"prebuiltVoiceConfig":{"voiceName":voice}}}}}).encode(),
      headers={"Content-Type":"application/json","x-goog-api-key":os.environ["GEMINI_API_KEY"]})
    raw=base64.b64decode(json.load(urllib.request.urlopen(r,timeout=300))["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
    if raw[:4]!=b"RIFF":
        buf=io.BytesIO()
        with wave.open(buf,"wb") as w: w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(raw)
        raw=buf.getvalue()
    open("out/voice.wav","wb").write(raw)

def split(lengths,names):
    import re
    total=seconds("out/voice.wav")
    log=subprocess.run(["ffmpeg","-i","out/voice.wav","-af","silencedetect=noise=-35dB:d=0.25","-f","null","-"],capture_output=True,text=True).stderr
    pauses=[(float(a)+float(b))/2 for a,b in zip(re.findall(r"silence_start: ([\d.]+)",log),re.findall(r"silence_end: ([\d.]+)",log))]
    cuts=[0.0];done=0
    for size in lengths[:-1]:
        done+=size;guess=total*done/sum(lengths)
        near=[p for p in pauses if p>cuts[-1]+.8 and abs(p-guess)<3]
        cuts.append(min(near,key=lambda p:abs(p-guess)) if near else max(guess,cuts[-1]+.8))
    cuts.append(total)
    if any(b-a<.5 for a,b in zip(cuts,cuts[1:])): raise ValueError("could not split voice")
    for name,a,b in zip(names,cuts,cuts[1:]):
        run("ffmpeg","-y","-loglevel","error","-i","out/voice.wav","-ss",str(a),"-to",str(b),name)

def gemini_voices(scenes,chars):
    """One request per character, so each keeps its own male or female voice."""
    import time
    groups={}
    for n,x in enumerate(scenes): groups.setdefault(x.get("speaker"),[]).append(n)
    used={"male":0,"female":0}
    for k,(who,ids) in enumerate(groups.items()):
        g=gender(chars.get(who,{}));pool=FEMALE if g=="female" else MALE
        voice=pool[used[g]%len(pool)];used[g]+=1
        if k: time.sleep(25)
        speak([TAGS.get(scenes[n].get("mood"),"")+" "+scenes[n]["text"] for n in ids],voice)
        split([len(scenes[n]["text"]) for n in ids],[f"out/{n}.wav" for n in ids])
        print("Voice",who,g,voice)

def backup_voice(x,chars,path):
    c=chars.get(x.get("speaker"),{});rate,pitch=EDGE.get(x.get("mood"),(0,0))
    names=list(chars);i=names.index(x["speaker"]) if x.get("speaker") in names else 0
    pitch+=[0,6,-8,12,-14,18][i%6]
    voice="hi-IN-SwaraNeural" if gender(c)=="female" else "hi-IN-MadhurNeural"
    run("edge-tts","--voice",voice,f"--rate={rate:+d}%",f"--pitch={pitch:+d}Hz","--text",x["text"],"--write-media",path)

def main():
    data=story(); os.makedirs("out",exist_ok=True); parts=[]
    natural=False
    if not TEST and os.environ.get("GEMINI_API_KEY"):
        try: gemini_voices(data["scenes"],data.get("characters",{})); natural=True; print("Voice: Gemini")
        except Exception as e: print("Gemini voice failed, using backup voice:",e)
    for n,sc in enumerate(data["scenes"]):
        a,v=f"out/{n}.{'wav' if natural else 'mp3'}",f"out/{n}.mp4"
        if natural: pass
        elif TEST: run("ffmpeg","-y","-loglevel","error","-f","lavfi","-i","anullsrc=r=24000:cl=mono","-t","2.6",a)
        else: backup_voice(sc,data.get("characters",{}),a)
        dur=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",a]))+(0 if natural else .2)
        N=math.ceil(dur*F); bgs=data.get("backgrounds",{}); bg=background(bgs.get(sc.get("place"),{}))
        p=subprocess.Popen(["ffmpeg","-y","-loglevel","error","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}","-r",str(F),"-i","-","-i",a,"-af","apad","-shortest","-c:v","libx264","-preset","veryfast","-pix_fmt","yuv420p","-c:a","aac","-ar","44100","-ac","2",v],stdin=subprocess.PIPE)
        for i in range(N):
            im=render(sc,i/F,i/N,bg,data.get("characters",{}))
            ImageDraw.Draw(im).rectangle([0,0,int(W*(n+i/N)/len(data["scenes"])),14],fill=(255,60,90))
            p.stdin.write(im.tobytes())
        p.stdin.close()
        if p.wait(): sys.exit("ffmpeg failed")
        if sc.get("shake"):
            run("ffmpeg","-y","-loglevel","error","-i",v,"-f","lavfi","-i","aevalsrc='0.6*sin(2*PI*65*t)*exp(-6*t)':s=44100:d=0.8","-filter_complex","[0:a][1:a]amix=inputs=2:duration=first:normalize=0[a]","-map","0:v","-map","[a]","-c:v","copy","-c:a","aac","-ar","44100","-ac","2",f"out/b{n}.mp4")
            os.replace(f"out/b{n}.mp4",v)
        parts.append(f"file '{n}.mp4'")
    open("out/list.txt","w").write("\n".join(parts))
    run("ffmpeg","-y","-loglevel","error","-f","concat","-i","out/list.txt","-c","copy","out/joined.mp4")
    tune="0.4*sin(2*PI*t*(262*eq(mod(floor(t*3),4),0)+330*eq(mod(floor(t*3),4),1)+392*eq(mod(floor(t*3),4),2)+330*eq(mod(floor(t*3),4),3)))*exp(-6*mod(t,1/3))"
    run("ffmpeg","-y","-loglevel","error","-i","out/joined.mp4","-f","lavfi","-i",f"aevalsrc='{tune}':s=44100","-filter_complex","[1:a]volume=0.07[m];[0:a][m]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5,aresample=44100[a]","-map","0:v","-map","[a]","-c:v","copy","-c:a","aac","out/final.mp4")
    open("out/title.txt","w",encoding="utf-8").write(data["title"])
    tags=["#"+str(t).lstrip("#").replace(" ","") for t in data.get("hashtags",["shorts","hindi","story"])][:8]
    if "#shorts" not in tags: tags.insert(0,"#shorts")
    open("out/description.txt","w",encoding="utf-8").write(str(data.get("description",data["title"]))+"\n\n"+" ".join(tags)); print("Done:",data["title"])
main()
