import subprocess,re,sys
pdf=sys.argv[1]
out=subprocess.run(["pdftotext","-bbox-layout",pdf,"-"],capture_output=True,text=True).stdout
pages=out.split("<page ")[1:]; n=len(pages)
def lines(i):
    return [(float(a),float(b),float(c)," ".join(re.findall(r'>([^<]+)</word>',t))) for a,b,c,t in re.findall(r'<line xMin="([\d.]+)" yMin="([\d.]+)" xMax="[\d.]+" yMax="([\d.]+)">(.*?)</line>',pages[i-1],re.S) if float(b)<712]
top=85.0; bot=709.0; col=bot-top
pR,yR=[(i,b) for i in range(1,n+1) for a,b,c,t in lines(i) if t.startswith("REFERENCES")][0]
# refs end: PROMPT heading
pA,yA=[(i,b) for i in range(pR,n+1) for a,b,c,t in lines(i) if t=="PROMPT"][0]
def pos(p,x_left,y): return (p-1)*2*col + (0 if x_left else col) + (y-top)
xRleft=[a for a,b,c,t in lines(pR) if t.startswith("REFERENCES")][0]<300
xAleft=[a for a,b,c,t in lines(pA) if t=="PROMPT"][0]<300
refs=pos(pA,xAleft,yA)-pos(pR,xRleft,yR)
L=lines(n); endL=max([c for a,b,c,t in L if a<300] or [top]); endR=max([c for a,b,c,t in L if a>=300] or [top])
total=(n-1)*2*col + (endL-top) + (endR-top)
print(pR,round(yR),pA,round(yA),xAleft,round(endL),round(endR)); print("pages=%d refs=%.3fpg counted=%.3f"%(n,refs/(2*col),(total-refs)/(2*col)))
