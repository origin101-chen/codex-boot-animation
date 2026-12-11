"""Render the continuous silent shot from the anticipation, awaken and settle cels.

Key art was created with built-in ImageGen. The following production prompts are
kept with the source so the three cinema cels can be revised independently.

awaken:
Use the supplied reference design to draw ONE cinematic anime animation keyframe, landscape 16:9, full bleed. Exact same white-haired horned lavender dragon girl, temple braided rosette accessory, violet eyes, long windblown ivory-lilac hair, white high-neck embroidered formal gown, translucent lavender wings. Waist-up dynamic three-quarter portrait: face and eyes around 68% across and 30% down, turns attentively toward viewer, one open upturned hand EXTENDED toward screen left (palm around 44% across, 60% down); expressive flowing sleeve. Both ivory curved horns, hand, and face clear of border. Dramatic airborne strands arc to the right, wind in cloth. Left third is spacious, very dark indigo night air, luminous atmospheric violet light and delicate floating stardust, soft rim light, a single point of light just above her palm. Clean polished hand-drawn professional anime OP key animation, graphic values and subtle pearl highlights, wonderful acting in a single frame. No text, no watermark, no extra characters or collage. This is an intermediate film plate for a silent Codex boot sequence.

anticipation:
Directly edit this exact anime animation frame to make its preceding cel, a quiet anticipation pose. Match the input canvas, crop, face proportions, its line weight, colors, anatomy, clothes, starry background, and ALL major forms, keep same camera and scale; preserve exact character. Changes: both eyes fully CLOSED with two beautiful relaxed eyelashes and no visible irises, chin gently bowed, her extended forearm and open hand on the image left about one palm lower, fingers softly curled inward, before the hand rises. Hair strands settling downward slightly. The projected magical point over hand has not lit yet, erase it. Same wide cinematic 16:9 still. One full bleed frame only. No text or layout change.

settle:
Edit this exact single cel to make the immediately following settling pose of the same animated shot. Exact same framing, face scale, facial identity, clothes, same extended hand and fingers in almost exactly the same position, wings, background, all ornaments and star over the palm. Only a small change of acting: her parted lips close into a small warm serene smile, her violet eyes soften and look toward viewer, chin gently tilted, the long windblown hair to image-right continues drifting slightly, folds and wisps settle. Keep hand open steady as if holding the glowing title later. Do not mirror, zoom or move the camera. Original cinematic polished anime shading, 16:9 full bleed matching first frame. No lettering.
"""
import math
from pathlib import Path
import subprocess
import sys

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.interpolate import LinearNDInterpolator
from scipy.spatial import Delaunay

folder = Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent
art = Path(sys.argv[2]) if len(sys.argv)>2 else folder/'无声版原画'
W, H, FPS, COUNT = 1920, 1080, 60, 456
gw, gh = 640, 360
cv.setNumThreads(4)


def ease(v):
    v = np.clip(v, 0, 1)
    return v*v*(3-2*v)


def beat(t, lo, hi):
    return ease((t-lo)/(hi-lo))


def grid(w, h):
    x, y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    return np.dstack((x, y))


def sample(img, coordinates):
    return cv.remap(img, coordinates.astype(np.float32, copy=False), None, cv.INTER_LINEAR,
                    borderMode=cv.BORDER_REPLICATE)


def draw_art(img, coordinates):
    # Project directly onto the original cel to avoid scaling the linework twice.
    source = coordinates*np.float32([img.shape[1]/W, img.shape[0]/H])
    return cv.remap(img, source.astype(np.float32, copy=False), None, cv.INTER_CUBIC,
                    borderMode=cv.BORDER_REPLICATE)


def load(name):
    pic = cv.imdecode(np.fromfile(art / name, dtype=np.uint8), cv.IMREAD_COLOR)
    if pic is None:
        raise ValueError(f'Cannot load animation cel: {name}')
    return pic


small = grid(gw, gh)
screen = grid(W, H)
sx = np.float32([gw/1672, gh/941])
bord = np.float32([[0,0],[1673,0],[0,942],[1673,942],[0,470],[1673,470],[830,942],[800,0]])
# Corresponding landmarks on the two drawings, in original art pixels.
closed = [[341,695],[372,693],[397,704],[398,750],[427,804],[572,789],[595,744],
          [610,863],[706,710],[826,420],[992,454],
          [1136,403],[1146,435],[1231,202],[1320,246],[943,105],[1280,104],
          [431,666],[840,250],[480,380],[130,490],[115,700],[133,840],[903,725]]
opened = [[241,609],[308,567],[365,570],[371,626],[422,700],[569,703],[592,660],
          [609,776],[727,655],[834,420],[1003,432],
          [1131,370],[1141,416],[1232,188],[1318,230],[944,101],[1281,103],
          [456,590],[840,250],[480,380],[130,490],[115,700],[133,840],[903,718]]
closed.extend([[1032,362],[1054,359],[1055,365],[1083,350],
               [1143,327],[1173,319],[1174,324],[1208,298],
               [1110,372],[1031,310],[1162,267],[1089,335]])
opened.extend([[1012,318],[1049,294],[1054,328],[1076,305],
               [1136,274],[1166,249],[1166,285],[1202,247],
               [1103,326],[1030,274],[1154,229],[1089,295]])


class Eyelids:
    """Render one ink contour over the unmoving eye artwork, on a rigid face plane."""
    def __init__(self, shut_art, art):
        from scipy.interpolate import PchipInterpolator
        self.source=art
        self.shut_art=shut_art
        self.patch=cv.resize(art[208:358,985:1241],(1024,600),interpolation=cv.INTER_CUBIC).astype(np.float32)
        self.yy,self.xx=np.mgrid[:600,:1024].astype(np.float32)
        # Pair the actual ink centerlines on the two drawings, from corner to corner.
        definitions=[
            ([96,125,158,202,247,291,328,351,366],
             [440,418,384,362,351,355,363,376,386],
             [440,451,464,476,480,465,445,420,386],
             [127,152,177,208,249,291,320,341,361],
             [461,451,443,450,448,433,418,405,403]),
            ([580,605,643,687,728,768,811,850,895],
             [294,263,225,198,182,175,176,182,158],
             [294,302,309,313,302,284,247,203,158],
             [585,603,637,681,725,763,806,842,879],
             [322,308,306,303,295,278,246,217,180]),
        ]
        self.eyes=[]
        x=self.xx[0]
        for columns,opened,rest,mapped,ink in definitions:
            def spline(values):
                return PchipInterpolator(columns,values)(np.clip(x,columns[0],columns[-1])).astype(np.float32)
            top,closed,registered_x,registered_y=map(spline,(opened,rest,mapped,ink))
            registered_x+=np.minimum(x-columns[0],0)+np.maximum(x-columns[-1],0)
            horizontal=ease((x-columns[0]+16)/13)*ease((columns[-1]+16-x)/13)
            region=horizontal*ease((self.yy-top+46)/22)*ease((closed+37-self.yy)/18)
            self.eyes.append((top,closed,registered_x,registered_y,region))

    def paint_delta(self,t):
        if t>=1.91:return None
        out=self.patch.copy()
        for i,(top,closed,sx,sy,region) in enumerate(self.eyes):
            p=beat(t,1.36+i*.012,1.86+i*.012)
            line=closed+(top-closed)*p
            # Move the original painted lid, crease and lashes together. Their texture is
            # sampled at its original scale. No blur, inpainting or optical flow acts on this layer.
            cx=np.broadcast_to(995+(sx-1.5)/4,self.yy.shape)
            cy=250+(sy+self.yy-line-1.5)/4
            rgb=cv.remap(self.shut_art,np.dstack((cx,cy)).astype(np.float32),None,
                         cv.INTER_CUBIC,borderMode=cv.BORDER_REPLICATE)
            # Reveal the iris underneath the single moving lash, preserving the iris geometry.
            reveal=ease((self.yy-line-8)/4)*beat(p,0,.24)
            # As the natural lash reaches its original open position, hand back its fine tips.
            native=beat(p,.95,1)
            a=(region*(1-reveal)*(1-native))[:,:,None]
            out=out*(1-a)+rgb*a
        return (out-self.patch).astype(np.float32)
    def composite(self,frame,coordinates,p,t):
        # Register the whole eye area by a single rigid motion, independent of the body's optical flow.
        pos=(coordinates*np.float32([self.source.shape[1]/W,self.source.shape[0]/H])).astype(np.float32)
        phase=1-p
        pos[:,:,0]-=9*phase
        pos[:,:,1]-=45*phase
        dist=((pos[:,:,0]-1110)/174)**2+((pos[:,:,1]-293)/100)**2
        alpha=ease((1.48-dist)/.43)
        rows,cols=np.nonzero(alpha)
        if len(rows):
            roi=np.s_[rows.min():rows.max()+1,cols.min():cols.max()+1]
            local=pos[roi]
            face=cv.remap(self.source,local,None,cv.INTER_CUBIC,borderMode=cv.BORDER_REPLICATE).astype(np.float32)
            change=self.paint_delta(t)
            if change is not None:
                # Project the enlarged ink directly to the output pixel grid, avoiding a
                # downsample/re-enlarge cycle precisely when the eyelid is in motion.
                uv=(local-np.float32([985,208]))*4+1.5
                face+=cv.remap(change,uv,None,cv.INTER_CUBIC,borderMode=cv.BORDER_CONSTANT)
                np.clip(face,0,255,out=face)
            w=alpha[roi][:,:,None]
            frame[roi]=np.uint8(frame[roi]*(1-w)+face*w+.5)
        return frame

class RegisteredCels:
    """Use a common triangle mesh so the lash, cheek, silk and fingertips have continuous boundaries."""
    def __init__(self, a, b):
        self.a,self.b=a,b
        self.pa=np.vstack((bord,closed)).astype(np.float32)*sx
        self.pb=np.vstack((bord,opened)).astype(np.float32)*sx
        self.tris=Delaunay((self.pa+self.pb)/2).simplices
        self.refine=cv.DISOpticalFlow_create(cv.DISOPTICAL_FLOW_PRESET_MEDIUM)
        self.refine.setFinestScale(0)
        self.eyes=Eyelids(a,b)
        self.initial_offset=self.registration(0.)

    def registration(self,p):
        points=(self.pa*(1-p)+self.pb*p).astype(np.float32)
        delta=np.zeros_like(small)
        for tri in self.tris:
            mid=points[tri]
            x0,y0=np.maximum(0,np.floor(mid.min(axis=0)).astype(int))
            x1,y1=np.minimum([gw,gh],np.ceil(mid.max(axis=0)).astype(int)+1)
            if x1<=x0 or y1<=y0: continue
            pts=small[y0:y1,x0:x1]
            matrix=cv.getAffineTransform(mid,self.pb[tri]-self.pa[tri])
            region=cv.transform(pts,matrix)
            inside=np.zeros((y1-y0,x1-x0),np.uint8)
            cv.fillConvexPoly(inside,np.rint((mid-[x0,y0])*16).astype(np.int32),1,shift=4)
            np.copyto(delta[y0:y1,x0:x1],region,where=inside[:,:,None].astype(bool))
        return cv.resize(delta,(W,H))*np.float32([W/gw,H/gh])

    def frame(self,coordinates,p,t):
        if p>.9999:return draw_art(self.b,coordinates)
        field=sample(self.initial_offset if p<=.0001 else self.registration(p),coordinates)
        right_coordinates=coordinates+(1-p)*field
        coverage=ease((p-.34)/.32)
        if coverage<=.001:
            return self.eyes.composite(draw_art(self.a,coordinates-p*field),coordinates,p,t)
        if coverage>=.999:
            full=draw_art(self.b,right_coordinates)
            return self.eyes.composite(full,coordinates,p,t)
        left=draw_art(self.a,coordinates-p*field)
        right=draw_art(self.b,right_coordinates)
        if .001<coverage<.999:
            # Match fine strands and fabric lines that are between the hand-set mesh landmarks.
            def gray(im):
                return cv.cvtColor(cv.resize(im,(gw,gh)),cv.COLOR_BGR2GRAY)
            ga,gb=gray(left),gray(right)
            def adjust(im,source,dest,amount):
                flow=self.refine.calc(source,dest,None)
                flow=cv.GaussianBlur(flow,(0,0),1.0)
                field=cv.resize(flow,(W,H))*np.float32([W/gw,H/gh])
                return sample(im,screen-field*amount)
            left=adjust(left,ga,gb,coverage)
            right=adjust(right,gb,ga,1-coverage)
        blended=cv.addWeighted(left,1-coverage,right,coverage,0)
        return self.eyes.composite(blended,coordinates,p,t)


def correspondence(a, b, pa=None, pb=None):
    # Seed dense registration with the hand, eyes and wrist; use optical flow for the cloth and hair.
    def direction(im0, im1, p0, p1):
        if p0 is None:
            guide = np.zeros_like(small)
        else:
            u = np.vstack((bord, p0)).astype(np.float32)*sx
            v = np.vstack((bord, p1)).astype(np.float32)*sx
            guide = LinearNDInterpolator(u, v-u, fill_value=0)(small).astype(np.float32)
            guide = cv.GaussianBlur(guide, (0,0), 1.8)
        g0 = cv.cvtColor(cv.resize(im0,(gw,gh)),cv.COLOR_BGR2GRAY)
        g1 = cv.cvtColor(cv.resize(im1,(gw,gh)),cv.COLOR_BGR2GRAY)
        aligned = sample(g1,small+guide)
        dis = cv.DISOpticalFlow_create(cv.DISOPTICAL_FLOW_PRESET_MEDIUM)
        dis.setFinestScale(0)
        local = dis.calc(g0,aligned,None)
        return (local+sample(guide,small+local)).astype(np.float32)
    return direction(a,b,pa,pb),direction(b,a,pb,pa)


class Transition:
    def __init__(self, a, b, marks_a=None, marks_b=None):
        self.a,self.b = a,b
        self.forward,self.back = correspondence(a,b,marks_a,marks_b)

    def frame(self, coordinates, p):
        if p <= .0001: return draw_art(self.a,coordinates)
        if p >= .9999: return draw_art(self.b,coordinates)
        def warped(img, flow, weight):
            offset = -flow*weight
            for _ in range(3):
                offset = -sample(flow, small+offset)*weight
            pixels = cv.resize(offset,(W,H))*np.float32([W/gw,H/gh])
            return draw_art(img,coordinates+sample(pixels,coordinates))
        left=warped(self.a,self.forward,p)
        right=warped(self.b,self.back,1-p)
        return cv.addWeighted(left,1-ease(p),right,ease(p),0)


anticipation,awake,settle = [load(n+'.png') for n in ('anticipation','awaken','settle')]
rise = RegisteredCels(anticipation,awake)
rest = Transition(awake,settle)
x,y = screen[:,:,0]/W,screen[:,:,1]/H
wind = np.clip((x-.71)/.26,0,1) * np.exp(-((y-.42)/.44)**2)
sleeve = np.exp(-((x-.28)/.29)**2-((y-.91)/.16)**2)

mask = Image.new('L',(W,H))
draw = ImageDraw.Draw(mask)
font = ImageFont.truetype('C:/Windows/Fonts/segoeuisl.ttf',124)
draw.text((W*.234,H*.463),'Codex',fill=255,font=font,anchor='mm',stroke_width=0)
letter = np.asarray(mask)/255.
ys,xs = np.nonzero(letter>.8)
rng = np.random.default_rng(47)
samps = rng.choice(len(xs),220,replace=False)
targets = np.column_stack((xs[samps],ys[samps]))
seeds = rng.random((len(samps),4))


def wordmark(frame,t,zoom,cx,cy):
    # Light emitted at the palm follows the same camera transform as the drawn hand.
    if t<3.05: return frame
    def project(px,py):
        return ((px-cx)*zoom+W/2,(py-cy)*zoom+H/2)
    ox,oy=project(.237*W,.555*H)
    # Keep the lettering in world space immediately above the hand.
    matrix=np.float32([[zoom,0,W/2-zoom*cx],[0,zoom,H/2-zoom*cy]])
    progress=np.clip((t-3.05)/1.9,0,1)
    glow=np.zeros((H//2,W//2),np.uint8)
    # Fractional pixel centers keep the brightest particles from jumping across the frame.
    for (tx,ty),(delay,bend,radius,angle) in zip(targets,seeds):
        phase=np.clip((progress-delay*.34)/.66,0,1)
        if phase<=0 or phase>=1: continue
        phase=ease(phase)
        dx,dy=project(tx,ty)
        arc=math.sin(math.pi*phase)
        px=ox+(dx-ox)*phase+arc*(bend-.5)*140
        py=oy+(dy-oy)*phase-arc*(16+38*angle)
        cv.circle(glow,(round(px*8),round(py*8)),14 if radius>.25 else 8,
                  int(255*arc*(.34+.58*radius)),-1,cv.LINE_AA,shift=4)
    wave=beat(t,3.52,5.18)
    reveal=np.clip((wave*1.42-(x-.145)/.177)*3.8,0,1)
    letters=cv.warpAffine((letter*reveal).astype(np.float32),matrix,(W,H))
    glow=glow.astype(np.float32)/255
    haze=cv.resize(cv.GaussianBlur(glow,(0,0),3.8),(W,H))
    points=cv.resize(glow,(W,H))
    halo=cv.GaussianBlur(cv.resize(letters,(W//4,H//4)),(0,0),2.4)
    aura=cv.resize(halo,(W,H))*.25+haze*2+points
    composite=frame.astype(np.float32)+aura[:,:,None]*np.float32([114,65,110])
    alpha=letters[:,:,None]*.98
    return np.uint8(np.clip(composite*(1-alpha)+np.float32([255,244,251])*alpha,0,255))


def shot(t):
    drift=beat(t,0,2.8)
    pull=beat(t,1.72,4.73)
    zoom=2.05-.10*drift-.915*pull-.024*beat(t,4.5,7.6)
    cx=W*(.665-.009*drift-.152*pull)
    cy=H*(.385+.014*drift+.100*pull)
    coord=(screen-np.float32([W/2,H/2]))/zoom+np.float32([cx,cy])
    coord[:,:,0]+=wind*(4.7*np.sin(2.8*t+7*y))+sleeve*2.8*np.sin(2*t+6*x)
    coord[:,:,1]+=wind*(4.1*np.sin(2.3*t+6*x))+sleeve*2*np.sin(2.6*t+8*x)
    if t<3.56:
        p=beat(t,.60,2.68)
        frame=rise.frame(coord,p,t)
    else:
        p=beat(t,3.66,6.62)
        frame=rest.frame(coord,p)
    light=.68+.32*beat(t,0,1.35)-.16*beat(t,7.12,7.6)
    frame=cv.convertScaleAbs(frame,alpha=light)
    return wordmark(frame,t,zoom,cx,cy)


cmd=['ffmpeg','-hide_banner','-loglevel','error','-y','-f','rawvideo','-vcodec','rawvideo',
     '-pix_fmt','bgr24','-s',f'{W}x{H}','-framerate',str(FPS),'-i','-','-map','0:v:0','-an',
     '-vf','scale=out_color_matrix=bt709,format=yuv420p',
     '-c:v','libx264','-preset','medium','-crf','15','-profile:v','high','-level:v','4.2',
     '-g','60','-bf','2','-refs','3','-maxrate','14M','-bufsize','14M',
     '-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709','-movflags','+faststart',
     str(folder/'Codex.mp4')]
with subprocess.Popen(cmd,stdin=subprocess.PIPE) as enc:
    count=min(COUNT,int(sys.argv[3])) if len(sys.argv)>3 else COUNT
    for i in range(count):
        frame=shot(i/FPS)
        if i==0: cv.imencode('.jpg',frame,[cv.IMWRITE_JPEG_QUALITY,94])[1].tofile(folder/'poster.jpg')
        enc.stdin.write(frame.tobytes())
    enc.stdin.close()
    if enc.wait(): raise RuntimeError('ffmpeg failed')
