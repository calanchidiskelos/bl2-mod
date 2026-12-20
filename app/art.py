"""Vector artwork for the dashboard. No files, fonts or images are downloaded."""
import math
import random

BG, NAV, TILE, LINE = "#101217", "#161920", "#1c2028", "#2c313c"
TEXT, DIM, QUIET, GOLD, GREEN = "#f4f4f6", "#b4bac8", "#959eaf", "#ffcb58", "#61d5b1"


def blend(a,b,f):
    f = min(1,max(0,f))
    return "#"+"".join(f"{round(int(a[i:i+2],16)*(1-f) + int(b[i:i+2],16)*f):02x}" for i in (1,3,5))


def mark(c,x,y):
    c.poly([(x+18,y),(x+34,y+9),(x+34,y+27),(x+18,y+36),(x+2,y+27),(x+2,y+9)],GOLD)
    c.poly([(x+19,y+6),(x+10,y+16),(x+16,y+16),(x+13,y+29),(x+26,y+14),(x+20,y+14),(x+23,y+6)],NAV)


def icon(c,kind,x,y,color,s=1):
    def line(*v):
        c.line([(x+i*s,y+j*s) for i,j in zip(v[::2],v[1::2])],color,1.8*s)
    def oval(a,b,w,h):
        c.oval(x+a*s,y+b*s,w*s,h*s,"",color,1.65*s)
    def box(a,b,w,h):
        c.rect(x+a*s,y+b*s,w*s,h*s,"",color,1.65*s)
    if kind=="chest":
        line(1,10,1,7,5,3,17,3,21,7,21,10,1,10)
        line(2,10,2,18,4,20,18,20,20,18,20,10)
        line(6,3,6,9);line(16,3,16,9)
        line(9,10,9,14,13,14,13,10);line(6,14,6,19);line(16,14,16,19)
    elif kind=="shuffle":
        line(1,5,5,5,16,17,21,17)
        line(1,17,5,17,8,14)
        line(13,8,16,5,21,5)
        line(18,2,21,5,18,8)
        line(18,14,21,17,18,20)
    elif kind=="crosshair":
        oval(3,3,16,16);oval(9,9,4,4)
        line(11,0,11,5);line(11,17,11,22)
        line(0,11,5,11);line(17,11,22,11)
    elif kind=="robot":
        line(1,6,6,3,16,3,21,6,20,16,14,20,8,20,2,16,1,6)
        line(5,9,10,11,12,11,17,9)
        line(8,15,14,15)
        line(11,3,11,0)
    elif kind=="shield":
        line(11,1,20,4,19,12,16,17,11,21,6,17,3,12,2,4,11,1)
        line(11,6,11,15)
        line(7,10,15,10)
    elif kind=="flight":
        line(1,7,21,1,15,21,10,12,1,7)
        line(10,12,21,1)
    elif kind=="library":
        for i in (2,13):
            for j in (2,13):
                box(i,j,7,7)
    elif kind=="controls":
        for yy,xx in ((4,6),(11,15),(18,9)):
            line(1,yy,xx-2.5,yy); line(xx+2.5,yy,21,yy); oval(xx-2.5,yy-2.5,5,5)
    elif kind=="party":
        oval(4,2,7,7); line(1,19,1,16,3,13,6,12,10,12,13,13,15,16,15,19)
        line(15,3,17,4,18,6,17,8,15,9); line(17,12,20,14,21,17,21,19)
    elif kind=="logs":
        box(3,2,16,18); line(7,7,15,7);line(7,11,15,11);line(7,15,11,15)
    elif kind=="settings":
        pts=[]
        for i in range(32):
            a=math.pi*2*i/32
            r=10 if i%4 in (0,1) else 7.6
            pts.extend((11+math.cos(a)*r,11+math.sin(a)*r))
        line(*pts,*pts[:2]);oval(7.5,7.5,7,7)
    elif kind=="gem":
        line(1,8,6,2,16,2,21,8,11,21,1,8,21,8)
        line(11,2,7,8,11,20,15,8,11,2)
    elif kind=="bell":
        line(1,17,4,13,4,9,5,6,8,3,14,3,17,6,18,9,18,13,21,17,1,17)
        line(11,1,11,3);line(9,20,13,20)
    elif kind=="lift":
        box(1,1,20,20);line(7,6,7,16);line(4,9,7,6,10,9);line(15,6,15,16);line(12,13,15,16,18,13)
    elif kind=="worm":
        line(2,17,3,11,6,7,9,5,15,4,20,6,17,8,21,11,18,14,19,17,14,18,11,20,5,20,2,17)
        line(7,19,10,14,15,12);line(4,10,8,12);line(6,7,10,9);line(11,5,13,8);line(2,15,6,16)
    elif kind=="wheel":
        oval(3,3,16,16);oval(8,8,6,6)
        for i,j in ((1,0),(0,1),(-1,0),(0,-1)):
            line(11+3*i,11+3*j,11+10*i,11+10*j)
    elif kind=="gate":
        line(2,20,2,2,20,2,20,20);line(2,8,20,8)
        for xx in (7,11,15):line(xx,3,xx,17)
    elif kind=="ring":
        oval(1,4,13,13);oval(8,5,13,13)
    elif kind=="bolt":
        line(13,1,3,13,10,13,8,21,19,9,12,9,13,1)
    elif kind=="horn":
        line(1,10,6,10,18,3,18,18,6,13,1,13,1,10);line(6,14,8,20,11,20,10,15)
    elif kind=="save":
        line(11,1,11,14);line(6,10,11,15,16,10);line(2,15,2,20,20,20,20,15)
    elif kind=="reset":
        line(2,3,2,9,8,9);line(2,9,5,5,10,3,15,4,19,8,19,14,16,18,11,20,6,18)
    elif kind=="check":line(3,11,9,17,19,5)
    elif kind=="arrow":line(8,5,14,11,8,17)
    elif kind=="back":line(14,5,8,11,14,17)
    elif kind=="info":oval(2,2,18,18);line(11,10,11,15);line(11,6,11,6.6)
    elif kind=="player":
        oval(7,2,8,8);line(3,20,3,17,5,14,8,13,14,13,17,14,19,17,19,20,3,20)
    elif kind=="refresh":
        line(19,2,19,8,13,8);line(19,8,16,4,12,2,7,3,3,7,2,12,5,17,10,20,15,19,19,15)


def panorama(c,x,w):
    """Sunset, layered mesas and radio towers. Coordinates relative to the right edge."""
    rnd=random.Random(916)
    h=168
    left=x+w-705
    def shape(cl,*pts):
        c.poly([(left+i,j) for i,j in pts],cl)
    def stroke(cl,width,*pts):
        c.line([(left+i,j) for i,j in pts],cl,width)
    c.rect(x,0,w,h,"#171a22")
    for y in range(0,h,2):
        c.rect(left,y,705,3,blend("#753f42","#ffaf50",min(1,y/104)))
    for i in range(60):
        sx=rnd.randint(20,693); sy=rnd.randint(6,96)
        c.oval(left+sx,sy,1.3,1.3,"#f7b578")
    cx,cy=460,79
    for radius,col in ((76,"#be6542"),(68,"#da7642"),(58,"#ffbd55"),(52,"#ffdd81")):
        c.oval(left+cx-radius,cy-radius,2*radius,2*radius,col)
    for i in range(14):
        px=rnd.randint(60,625); y=rnd.randint(31,96)
        length=min(702-px,rnd.randint(50,130))
        shape("#f7a353" if y>61 else "#e68d51",(px,y),(px+0.38*length,y-2),(px+length,y),(px+length*.2,y+1))
    # Far spires and rock shelves.
    shape("#ae5940",(0,70),(210,85),(268,64),(293,66),(302,74),(336,78),(350,91),(391,89),(409,99),(449,105),(456,91),(461,92),(465,76),(469,77),(475,99),(490,96),(502,88),(515,86),(532,74),(546,74),(562,57),(596,63),(613,87),(705,47),(705,h),(0,h))
    shape("#80403a",(0,61),(273,58),(310,42),(337,41),(347,46),(348,57),(353,63),(350,71),(354,86),(366,87),(372,104),(402,110),(407,104),(426,104),(438,111),(484,116),(511,102),(531,103),(542,89),(548,89),(554,70),(577,64),(584,51),(622,41),(705,59),(705,h),(0,h))
    shape("#d47441",(338,43),(347,47),(348,60),(353,64),(350,69),(354,86),(349,84),(344,59))
    shape("#583037",(0,86),(223,86),(241,49),(292,50),(302,54),(305,73),(310,76),(311,98),(322,102),(338,107),(342,117),(397,122),(419,133),(487,130),(526,118),(551,121),(570,107),(592,93),(602,55),(613,52),(622,39),(651,34),(666,50),(705,58),(705,h),(0,h))
    dark="#291f2a"
    shape(dark,(0,70),(211,43),(251,76),(262,70),(274,75),(281,99),(309,112),(312,120),(376,129),(398,138),(411,136),(444,148),(492,142),(513,135),(534,131),(540,124),(562,123),(570,127),(588,122),(614,92),(627,95),(639,57),(674,47),(689,17),(705,17),(705,h),(0,h))
    # Broken silhouettes of antennae, hanging cables.
    for a,b,tip in ((384,133,81),(540,128,45),(581,126,69),(664,74,16)):
        stroke(dark,2,(a-5,b),(a,tip),(a+5,b))
        stroke(dark,1,(a,tip-12),(a,tip+4))
        for yy in range(tip+3,b-4,9):
            stroke(dark,1,(a-3,yy),(a+3,yy+7))
        stroke(dark,2,(a-9,tip+7),(a+9,tip+7))
        stroke(dark,1,(a-6,tip+2),(a+6,tip+2))
        shape(dark,(a-10,b),(a-10,b-8),(a+6,b-10),(a+11,b))
    for a,b,u,v in ((384,540,88,52),(540,581,52,76),(581,664,76,23)):
        for dy in (0,4):
            stroke(dark,1,*[(a+(b-a)*t/22,u+(v-u)*t/22+dy+13*math.sin(math.pi*t/22)) for t in range(23)])
    for a,b in [(418,38),(398,34),(405,44),(505,28)]:
        stroke("#583037",1.3,(a-5,b-2),(a,b),(a+4,b-3))
    shape(BG,(0,127),(298,139),(329,142),(376,146),(418,158),(491,152),(531,146),(549,142),(561,143),(584,135),(614,138),(641,107),(657,104),(677,87),(705,80),(705,h),(0,h))
    # Fade the near ridge into the dark area behind the title.
    left_edge=max(left,x)
    end=max(left_edge,min(x+int(w*.42),left+310))
    c.rect(x,0,max(left_edge-x,0)+1,h,"#171a22")
    for j in range(0,int(end-left_edge)+1,3):
        part=j/max(1,end-left_edge)
        c.rect(left_edge+j,0,3.4,h,blend("#171a22","#302533",part**2))
    k=end-left
    shape("#302533",(k-3,0),(k+9,0),(k+26,15),(k+31,35),(k+40,40),(k+38,79),(k+58,89),(k+62,111),(k+105,123),(k+120,143),(k+183,h),(k-3,h))
    c.rect(x,h,w,2,BG)
