"""Render the Codex intro from normalized animation geometry and 4× anime masters."""

import argparse
from dataclasses import dataclass
import math
from pathlib import Path
import subprocess

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.interpolate import PchipInterpolator

RIG_W, RIG_H = 1672, 941
FPS, LENGTH = 60, 7.6
SAMPLES = (.50, 5.50)

WING = [(414,628),(447,580),(486,539),(553,496),(640,455),(741,426),(808,409),
        (868,375),(951,380),(1011,566),(849,753),(763,706),(652,634),(605,675),
        (563,636),(525,602),(480,602),(446,622)]
HEAD = [(703,390),(722,326),(800,282),(852,215),(871,116),(893,0),(1671,0),
        (1671,42),
        (1671,940),(944,940),(897,658),(835,527),(823,456)]
CORE = [(984,139),(1054,90),(1249,109),(1279,174),(1270,222),(1350,241),
        (1286,301),(1300,365),(1363,444),(1434,563),(1417,639),(1324,690),
        (1373,768),(1450,940),(459,940),(578,868),(678,730),(794,654),
        (857,537),(926,489),(973,450),(993,410),(994,374),(965,314),(955,244)]
SILK = [(14,940),(32,892),(71,844),(125,804),(175,781),(283,813),(369,815),
        (449,783),(547,753),(666,754),(873,831),(900,940)]
SLEEVE = [(537,650),(608,650),(693,593),(814,591),(908,576),(973,767),
          (963,940),(354,940),(433,820),(527,740)]
PALM_OPEN = [(229,610),(250,593),(306,590),(302,564),(315,564),(342,601),
             (366,609),(362,567),(379,567),(419,587),(482,621),(562,648),
             (626,666),(655,763),(556,723),(501,704),(415,709),(353,700),
             (279,672)]
def ease(a):
    a = np.clip(a, 0, 1)
    return a*a*(3-2*a)


def ramp(t, start, end):
    return float(ease((t-start)/(end-start)))


def grid(w, h):
    return np.dstack(np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32)))


def remap(img, coords, mode=cv.INTER_LINEAR, border=cv.BORDER_REPLICATE):
    return cv.remap(img, coords.astype(np.float32, copy=False), None, mode, borderMode=border)


def polygon(points, softness=0):
    mask = np.zeros((RIG_H, RIG_W), np.uint8)
    cv.fillPoly(mask, [np.int32(points)], 255, cv.LINE_AA)
    value = mask.astype(np.float32)/255
    return cv.GaussianBlur(value, (0, 0), softness) if softness else value


def expanded(mask, radius):
    kernel = cv.getStructuringElement(cv.MORPH_ELLIPSE, (radius*2+1, radius*2+1))
    return cv.dilate(mask, kernel)


def reference_matte(image):
    """Key the indigo sky around the traced silhouette without smoothing drawing detail."""
    solid = polygon(CORE, 4)
    sleeve = polygon(SLEEVE, 8)
    wing = polygon(WING, 7)
    silk = polygon(SILK, 9)
    palm = polygon(PALM_OPEN, 2)
    broad = np.maximum.reduce([polygon(HEAD, 5), expanded(wing, 19),
                               expanded(silk, 13), expanded(palm, 9),expanded(sleeve, 7)])
    b,g,r = cv.split(image.astype(np.float32)/255)
    # Soft atmospheric light in the plates is smoother than the hair and fabric detail.
    # Keep strong lavender silhouettes and retain a narrow antialiased fringe.
    level = .65*g+.35*r
    floor = .245+.063*(np.arange(RIG_H, dtype=np.float32)[:,None]/RIG_H)
    sky = ease((level-floor)/.165)
    sig = np.maximum(r-.56*b, g-.45*b)
    saturation_gate = ease((sig+.009)/.135)
    key = sky*(.18+.82*saturation_gate)
    key = np.maximum(key, ease((level-.38)/.30)*saturation_gate)
    # Structural areas hold the translucent wing and cloth even in dark folds.
    wing_key = wing*ease((level-.27)/.17)*(.50+.50*saturation_gate)
    silk_key = silk*ease((level-.28)/.20)
    palm_key = palm*ease((level-.30)/.22)
    sleeve_key = sleeve*ease((level-.37)/.18)*(.80+.20*saturation_gate)
    a = np.maximum.reduce([broad*key, solid, wing_key, silk_key, palm_key, sleeve_key])
    clear_palm_gap(a, level)
    a = np.clip((a-.026)/.974, 0, 1)
    # Remove isolated keyed sky specks while preserving attached hair and silk filaments.
    components, labels, stats, _ = cv.connectedComponentsWithStats(np.uint8(a>.054), 8)
    keep = (stats[:,cv.CC_STAT_AREA]>=15)
    keep[0]=False
    a *= expanded(np.float32(keep[labels]), 2)
    return np.uint16(a*65535+.5)


@dataclass(frozen=True)
class Eye:
    """Landmarks from the painted frames, in original-art pixels."""

    x: tuple
    top: tuple
    bottom: tuple
    shut_x: tuple
    shut_y: tuple


EYES = (
    Eye((1009,1016,1025,1036,1047,1058,1067,1074,1081),
        (335,330,324,319,316,315,316,318,324),
        (335,338,341,344,345,343,339,333,324),
        (1026.8,1033,1039.3,1047,1057.3,1067.8,1075,1080.3,1085.3),
        (365.3,362.8,360.8,362.5,362,358.3,354.5,351.3,350.8)),
    Eye((1133,1140,1151,1162,1173,1184,1195,1204,1212),
        (292,285,276,271,268,267,265,264.5,261.5),
        (292,294,296,296.5,294,290.5,284,275,261.5),
        (1141.3,1145.8,1154.3,1165.3,1176.3,1185.8,1196.5,1205.5,1214.8),
        (330.5,327,326.5,325.8,323.8,319.5,311.5,304.3,295.0)),
)

def mix(a, b, p):
    return a+(b-a)*p


def sample_art(img, x, y):
    x,y = img.sample_map(x,y)
    shape = np.broadcast_shapes(x.shape,y.shape)
    coords = np.stack((np.broadcast_to(x,shape),np.broadcast_to(y,shape)),axis=-1)
    return remap(img.pixels,coords,cv.INTER_CUBIC).astype(np.float32)


def curve(knots, x):
    xs,ys = map(np.float32,knots)
    u = np.clip(x,xs[0],xs[-1])
    result = PchipInterpolator(xs,ys)(u).astype(np.float32)
    return result


def local_grid(box, scale=6):
    x0,y0,x1,y1 = box
    size = (x1-x0,y1-y0)
    x = np.float32(x0)+(np.arange(size[0]*scale,dtype=np.float32)+.5)/scale-.5
    y = np.float32(y0)+(np.arange(size[1]*scale,dtype=np.float32)+.5)/scale-.5
    return x[None,:],y[:,None]


def skin_correction(target, source, ring):
    # Solve a robust color offset from valid skin at the feather edge.
    good = (ring>.3)
    good &= (target[:,:,1]>142) & (source[:,:,1]>142)
    good &= (target[:,:,2]>target[:,:,0]+3) & (source[:,:,2]>source[:,:,0]+3)
    good &= np.max(abs(target-source),axis=2)<45
    if not np.any(good):
        return np.zeros(3,np.float32)
    return np.clip(np.median((target-source)[good],axis=0),-25,25)


def smoother(x):
    x = float(np.clip(x,0,1))
    return x*x*x*(10+x*(-15+6*x))


class LidMesh:
    """Piecewise affine inverse maps for curved bands split into local triangles."""

    def __init__(self,x,y,columns):
        self.y = y
        self.columns = columns
        self.cell = np.clip(np.searchsorted(columns,x,side='right')-1,0,len(columns)-2)
        self.u = (x-columns[self.cell])/(columns[self.cell+1]-columns[self.cell])

    def project(self,source,target):
        i,u = self.cell,self.u
        result = np.broadcast_to(self.y,(self.y.shape[0],u.shape[1])).copy()
        for row in range(len(target)-1):
            dt,db = target[row],target[row+1]
            st,sb = source[row],source[row+1]
            top = mix(dt[i],dt[i+1],u)
            low = mix(db[i],db[i+1],u)
            diagonal = mix(db[i],dt[i+1],u)
            target_upper = (self.y-top)/np.maximum(.16,db[i]-dt[i])
            target_lower = (low-self.y)/np.maximum(.16,db[i+1]-dt[i+1])
            a = mix(st[i],st[i+1],u)+target_upper*(sb[i]-st[i])
            b = mix(sb[i],sb[i+1],u)-target_lower*(sb[i+1]-st[i+1])
            use = (self.y>=top)&(self.y<low)
            np.copyto(result,np.where(self.y<diagonal,a,b),where=use)
        return result


class Eyelid:
    """Articulated eye socket. Its mapped opening carries one intact upper lash."""

    def __init__(self,spec,plate,closed,glint):
        left,right = spec.x[0],spec.x[-1]
        x0,x1 = left-8,right+9
        y0,y1 = min(spec.top)-13,max(spec.bottom)+11
        y0,y1 = math.floor(y0),math.ceil(y1)
        self.roi = np.s_[y0:y1,x0:x1,:3]
        x,y = local_grid((x0,y0,x1,y1))
        self.x,self.y,self.plate,self.closed = x,y,plate,closed
        self.original = sample_art(plate,x,y)
        cols = np.linspace(x0,x1,math.ceil((x1-x0)/1.5)+1,dtype=np.float32)
        self.mesh = LidMesh(x,y,cols)
        tx = curve((spec.x,spec.top),cols)
        bx = curve((spec.x,spec.bottom),cols)
        self.span = np.maximum(.5,bx-tx)
        self.center = np.maximum(0,np.sin(np.pi*np.clip((cols-left)/(right-left),0,1)))**1.2
        self.center *= ease(self.span/9)
        self.shut_x = curve((spec.x,spec.shut_x),x)+x-np.clip(x,left,right)
        self.shut_y = curve((spec.x,spec.shut_y),x)
        self.open_top = tx
        self.open_bottom = np.maximum(bx,tx+.55)
        self.roof = tx-11.3
        self.floor = self.open_bottom+8

        # Thin bands immediately above and below the live aperture preserve lash weight.
        self.source = np.float32([self.roof,tx-7.9,tx,self.open_bottom,self.floor])
        top = np.interp(x,cols,tx).astype(np.float32)
        low = np.interp(x,cols,self.open_bottom).astype(np.float32)
        width = low-top
        self.closed_line = np.interp(x,cols,self.open_bottom-.45).astype(np.float32)
        sides = ease((x-left+6)/7)*ease((right+6-x)/7)
        fringe = ease((self.original[:,:,0]-self.original[:,:,2]+3)/22)
        rim = sides*ease((y-top+8.1)/4.1)*ease((low+6.5-y)/4.1)
        self.rim = rim*(1-fringe*np.maximum(ease((top+1-y)/4),.80*ease((8-width)/8)))
        self.glint = glint
        neutral = self.closed_texture(0)
        self.tint = skin_correction(self.original,neutral,2.5*self.rim*(1-self.rim))

    def closed_texture(self,breath):
        line = self.closed_line-breath
        distance = self.y-line
        source_y = self.shut_y+np.where(distance<0,distance*.73,distance*1.18)
        art = sample_art(self.closed,self.shut_x,source_y)
        luminance = .08*art[:,:,0]+.73*art[:,:,1]+.19*art[:,:,2]
        near_ink = ease((4.5-abs(distance))/3.2)
        soft_dark = (near_ink*ease((116-luminance)/82)*.23)[:,:,None]
        # Low contrast violet lifts only the deepest original ink. All contours, fine
        # lashes, eye shadow and the crease come from the painted closed drawing.
        art += np.maximum(np.float32([126,85,116])-art,0)*soft_dark
        return art

    def orbit(self,opening,smile,lower_lift):
        mid = self.center
        bottom = self.open_bottom-(lower_lift+.40*(1-opening))*mid
        active_top = self.open_top-1.8*(1-smile)*mid
        # The center and corners do not lift at the same rate. This inward-to-outward
        # bow preserves the shape of each iris as the upper lid changes curvature.
        arc = min(1,opening)+.19*math.sin(math.pi*opening)*mid
        upper = mix(bottom-.48,active_top,arc)
        upper = np.minimum(upper,bottom-.44)
        upper = np.maximum(self.roof+8.5,upper)
        return np.float32([self.roof,upper-7.9,upper,bottom,self.floor])

    def paint(self,frame,opening,smile,lower_lift,focus,breath=0):
        if opening>=1 and smile>=1 and lower_lift<=0 and focus>=1:
            return
        if opening<=0:
            put_texture(frame,self.roi,self.closed_texture(breath)+self.tint,self.rim)
            return
        target = self.orbit(opening,smile,lower_lift)
        uv_y = self.mesh.project(self.source,target)
        color = sample_art(self.plate,self.x,uv_y)
        # Use painted closed-eye shadow for the brow-side cells while they are
        # stretched. It contains no iris or lash; the live mesh still owns the
        # whole opening and its one intact upper lash.
        if opening<.85:
            native_lash = np.interp(self.x,self.mesh.columns,self.open_top).astype(np.float32)
            distance = native_lash-uv_y
            skin_y = self.shut_y-np.clip(distance*.80+2.4,5.5,18.0)
            shadow = sample_art(self.closed,self.shut_x,skin_y)+self.tint
            material = ease((distance-3.3)/4.9)*(1-ease((opening-.53)/.32))
            color = mix(color,shadow,material[:,:,None])
        if focus<1:
            cx,cy = self.glint
            zone = np.exp(-(((self.x-cx)/6.5)**2+((uv_y-cy)/4.7)**2))
            luma = .72*color[:,:,1]+.21*color[:,:,2]+.07*color[:,:,0]
            high = ease((luma-174)/54)
            energy = zone*high*.30*(1-focus)
            color -= (np.maximum(color-np.float32([152,103,143]),0)*energy[:,:,None])
        # At the first few percent of motion, the two lashes occupy one narrow
        # band. Transfer their pigment before a visible aperture has formed.
        handoff = ease(opening/.135)
        if handoff<1:
            color = mix(self.closed_texture(breath)+self.tint,color,handoff)
        put_texture(frame,self.roi,color,self.rim)


class FaceMovement:
    """Compact skin-only moves for the brow and the apples of the cheeks."""

    def __init__(self,plate,center,radius):
        cx,cy = center
        rx,ry = radius
        box=(math.floor(cx-rx-3),math.floor(cy-ry-3),
             math.ceil(cx+rx+4),math.ceil(cy+ry+4))
        x0,y0,x1,y1 = box
        self.roi = np.s_[y0:y1,x0:x1,:3]
        l,t,r,b = plate.bounds(box)
        sx,sy = plate.scale
        self.grid = grid(r-l,b-t)
        x,y = (self.grid[:,:,0]+l+.5)/sx-.5,(self.grid[:,:,1]+t+.5)/sy-.5
        rr = ((x-cx)/rx)**2+((y-cy)/ry)**2
        self.mask = ease((1-rr)/.68).astype(np.float32)
        self.sy = sy
        image = plate.pixels[t:b,l:r].astype(np.float32)/255
        luma = .715*image[:,:,1]+.21*image[:,:,2]+.075*image[:,:,0]
        skin = ease((image[:,:,2]-image[:,:,0]+.035)/.13)
        self.color = self.mask*skin*ease((.94-luma)/.15)

    def paint(self,frame,lift,blush=0):
        if abs(lift)<.002 and blush<.001:
            return
        pixels,_ = frame.region(self.roi)
        target = pixels[:,:,:3]
        uv = self.grid.copy()
        uv[:,:,1] += self.mask*lift*self.sy
        warped = remap(target,uv,cv.INTER_CUBIC)
        if blush:
            pigment = np.float32([.39,.37,.82])
            warm = warped.astype(np.float32)
            warm += warm*(blush*self.color[:,:,None])*pigment
            warped = np.uint16(np.clip(warm,0,65535)+.5)
        np.copyto(target,warped,where=(self.mask>0)[:,:,None])


def put_texture(frame,roi,image,matte):
    pixels,(l,t,r,b) = frame.region(roi)
    size = (r-l,b-t)
    patch = cv.resize(image,size,interpolation=cv.INTER_AREA)/255
    weight = cv.resize(matte,size,interpolation=cv.INTER_AREA)
    sx,sy = frame.art.scale
    x = (np.arange(l,r,dtype=np.float32)[None,:]+.5)/sx-.5
    y = (np.arange(t,b,dtype=np.float32)[:,None]+.5)/sy-.5
    alpha = pixels[:,:,3].astype(np.float32)/65535
    patch = grade_foreground(patch,alpha,x,y)
    target = pixels[:,:,:3]
    blend = mix(target.astype(np.float32),patch*alpha[:,:,None]*65535,weight[:,:,None])
    target[:] = np.uint16(np.clip(blend,0,65535)+.5)


# Painted left corner, midline and right corner in the rest and smile drawings.
CLOSED_LIP = np.float32([(1125,402.3),(1129,400.7),(1133,400.0),(1137,399.5),
                         (1141,399.0),(1145,397.8),(1148,396.9)])
AWAKE_LIP = np.float32([(1117,369.3),(1121,367.1),(1125,365.5),(1130,364.3),
                        (1135,363.6),(1139,363.3),(1143,362.9)])
SMILE_LIP = np.float32([(1112,379.6),(1119,380.0),(1127,379.4),(1135,377.4),
                        (1143,374.2),(1150,370.1),(1156,364.4)])


def align_mouth(source=((1108,377),(1123,390),(1148,437))):
    # Fit a similarity from nose tip, philtrum and chin. Limit rotation so the
    # registration moves the original mouth plane without flattening its contour.
    a = np.float32(source)
    b = np.float32([(1110,355),(1124,368),(1143,424)])
    u,v = a-a.mean(0),b-b.mean(0)
    real = float(np.sum(u*v))
    imag = float(np.sum(u[:,0]*v[:,1]-u[:,1]*v[:,0]))
    angle = np.clip(math.atan2(imag,real),-.075,.075)
    scale = np.clip(math.hypot(real,imag)/np.sum(u*u),.96,1.06)
    c,s = scale*math.cos(angle),scale*math.sin(angle)
    mat = np.float32([[c,-s],[s,c]])
    return np.column_stack((mat,b.mean(0)-mat@a.mean(0)))


class Mouth:
    """Retain the painted rest lips and warp both corners toward the native smile."""

    def __init__(self, plate, closed, awake):
        box = (1100,349,1170,404)
        self.roi = np.s_[box[1]:box[3],box[0]:box[2],:3]
        self.x,self.y = local_grid(box)
        self.plate,self.closed = plate,closed
        self.original = sample_art(plate,self.x,self.y)
        affine = align_mouth()
        self.inverse = cv.invertAffineTransform(affine)
        self.rest = cv.transform(CLOSED_LIP[None,:,:],affine)[0]
        self.matte = self.mouth_area(self.rest,SMILE_LIP)
        x,y = self.x,self.y
        start = self.rest_sample(x,y)
        self.tint = skin_correction(self.original,start,3*self.matte*(1-self.matte))
        # Original launch clip used the hand-painted, slightly parted mouth from
        # the second cel once the eyes opened. Register its facial plane separately.
        self.awake = awake
        align_awake = align_mouth(((1104,335),(1122,353),(1141,418)))
        self.awake_inverse = cv.invertAffineTransform(align_awake)
        self.awake_lip = cv.transform(AWAKE_LIP[None,:,:],align_awake)[0]
        self.awake_matte = self.mouth_area(self.awake_lip,SMILE_LIP)
        awake_color = self.awake_sample(x,y)
        self.awake_tint = skin_correction(self.original,awake_color,
                                         3*self.awake_matte*(1-self.awake_matte))

    @staticmethod
    def face_sample(image,transform,x,y):
        a,b,c,d,e,f = transform.ravel()
        return sample_art(image,a*x+b*y+c,d*x+e*y+f)

    def rest_sample(self,x,y):
        return self.face_sample(self.closed,self.inverse,x,y)

    def awake_sample(self,x,y):
        return self.face_sample(self.awake,self.awake_inverse,x,y)

    def mouth_area(self, rest, smile):
        x,y = self.x,self.y
        top = np.minimum(curve(rest.T,x),curve(smile.T,x))
        bottom = np.maximum(curve(rest.T,x),curve(smile.T,x))
        x0,x1 = min(rest[0,0],smile[0,0]),max(rest[-1,0],smile[-1,0])
        width = ease((x-x0+8)/6)*ease((x1-x+8)/6)
        return width*ease((y-top+10)/6)*ease((bottom+13-y)/8)

    def registered(self, mid, target):
        x,y = self.x,self.y
        d = y-curve(mid.T,x)
        x0 = min(mid[0,0],target[0,0])
        x1 = max(mid[-1,0],target[-1,0])
        envelope = ease((x-x0+10)/8)*ease((x1+10-x)/8)*ease((12-np.abs(d))/9)
        aligned_x = curve((mid[:,0],target[:,0]),x)+(x-np.clip(x,mid[0,0],mid[-1,0]))
        aligned_y = curve(target.T,aligned_x)+d
        return mix(x,aligned_x,envelope),mix(y,aligned_y,envelope)

    def paint(self, frame, p, wake=0):
        if p>=1:
            return
        x,y = self.x,self.y
        if p<=0 and wake<=0:
            value = self.rest_sample(x,y)+self.tint
            matte = self.matte
        elif p<=0 and wake>=1:
            value = self.awake_sample(x,y)+self.awake_tint
            matte = self.awake_matte
        else:
            if p>0:
                phase = p
                begin,end = self.awake_lip,SMILE_LIP
                left = lambda u,v: self.awake_sample(u,v)+self.awake_tint
                right = lambda u,v: sample_art(self.plate,u,v)
                matte = self.awake_matte
            else:
                phase = wake
                begin,end = self.rest,self.awake_lip
                left = lambda u,v: self.rest_sample(u,v)+self.tint
                right = lambda u,v: self.awake_sample(u,v)+self.awake_tint
                matte = mix(self.matte,self.awake_matte,wake)
            trajectory = mix(begin,end,phase)
            ink_a = left(*self.registered(trajectory,begin))
            ink_b = right(*self.registered(trajectory,end))
            soft_a = cv.GaussianBlur(ink_a,(0,0),3.0)
            soft_b = cv.GaussianBlur(ink_b,(0,0),3.0)
            # Carry one fine lip contact along the registered corner curve at a time.
            if phase<.55:
                lip = (ink_a-soft_a)*mix(1,.76,ease((phase-.35)/.20))
            else:
                lip = (ink_b-soft_b)*mix(.76,1,ease((phase-.55)/.26))
            value = mix(soft_a,soft_b,ease((phase-.14)/.76))+lip
        put_texture(frame,self.roi,value,matte*(1-ease((p-.93)/.07)))


def clear_palm_gap(alpha, level):
    """Remove the sky left in the scallop between the left wing and the palm."""
    # Trace inside the wing's first scallop and across the top outline of the thumb.
    gap = polygon([(432,586),(450,579),(477,569),(502,564),(521,563),
                   (542,567),(558,575),(568,584),(576,596),(581,612),
                   (584,632),(585,647),(576,644),(567,639),(551,634),
                   (539,629),(527,620),(515,612),(500,606),(475,599),
                   (458,596),(441,594)],1.2)
    around_hand = polygon([(219,489),(440,488),(480,505),(520,550),(594,562),
                           (612,648),(578,699),(463,734),(306,718),(213,651)],4)
    # Only clear dark sky in the support around the hand, where it retains
    # nebula noise or a halo. The skin and wing pixels largely lie above this gate.
    sky = (1-ease((level-.515)/.113))*around_hand
    alpha *= 1-np.maximum(gap,sky)


def progressive_glow(progress):
    return float(ease(progress/.23)*(.58+.42*ease((progress-.18)/.82)))


class ArtImage:
    """All animation landmarks live in one normalized rig, independent of the raster."""

    def __init__(self,pixels):
        self.pixels = pixels
        h,w = pixels.shape[:2]
        self.scale = np.float32([w/RIG_W,h/RIG_H])

    def bounds(self,box):
        x0,y0,x1,y1 = np.rint(np.float32(box)*np.tile(self.scale,2)).astype(int)
        return (x0,y0,x1,y1)

    def sample_map(self,x,y):
        sx,sy = self.scale
        return ((x+.5)*sx-.5,(y+.5)*sy-.5)


class FaceTile:
    """A high-resolution mutable ROI avoids copying the entire 4× frame per pose."""

    def __init__(self,pixels,origin,art):
        self.pixels,self.origin,self.art = pixels,origin,art

    def copy(self):
        return FaceTile(self.pixels.copy(),self.origin,self.art)

    def region(self,roi):
        y,x,_ = roi
        bounds = self.art.bounds((x.start,y.start,x.stop,y.stop))
        l,t,r,b = bounds
        dx,dy = self.origin
        return self.pixels[t-dy:b-dy,l-dx:r-dx],bounds


def grade_foreground(image,alpha,x,y):
    b,g,r = cv.split(image)
    luma = .2126*r+.7152*g+.0722*b
    shoulder = np.exp(-(((x-1035)/172)**2+((y-466)/120)**2))
    rolloff = ease((luma-.73)/.27)*(.045+.096*shoulder)
    image *= 1-rolloff[:,:,None]
    neutral = np.mean(image,axis=2)
    decontaminate = ((1-alpha)*.16+.12*ease((luma-.46)/.37))
    image += (neutral[:,:,None]-image)*decontaminate[:,:,None]
    return image


def master_foreground(art,reference):
    """Retain the authored silhouette and let the SR image refine its narrow antialias band."""
    h,w = art.pixels.shape[:2]
    sx,sy = art.scale
    old = reference_matte(reference)
    old_level = cv.transform(reference.astype(np.float32)/255,
                             np.float32([[0,.65,.35]]))
    alpha = cv.resize(old,(w,h),interpolation=cv.INTER_LINEAR)
    result = np.empty((h,w,4),np.uint16)
    x = ((np.arange(w,dtype=np.float32)[None,:]+.5)/sx-.5)
    xl = np.broadcast_to(x,(192,w))
    for top in range(0,h,192):
        btm = min(h,top+192)
        height = btm-top
        strip = art.pixels[top:btm].astype(np.float32)/255
        y = (np.arange(top,btm,dtype=np.float32)[:,None]+.5)/sy-.5
        a = alpha[top:btm].astype(np.float32)/65535
        guide = cv.remap(old_level,xl[:height],np.broadcast_to(y,(height,w)),
                         cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE)
        level = .65*strip[:,:,1]+.35*strip[:,:,2]
        # Do not key new flecks beyond the established silhouette. Keep thin eligible
        # features while discouraging dark spill in the existing transitional alpha.
        edge = a*(1-a)
        a = np.clip(a+edge*np.clip((level-guide)*2.35,-.30,.30),0,1)
        strip = grade_foreground(strip,a,x,y)
        result[top:btm,:,:3] = np.uint16(np.clip(strip*a[:,:,None],0,1)*65535+.5)
        result[top:btm,:,3] = np.uint16(a*65535+.5)
    return result


def ellipse_mask(cx,cy,rx,ry):
    u,v = np.ogrid[:RIG_H,:RIG_W]
    radius = ((u-cy)/ry)**2+((v-cx)/rx)**2
    return ease((1-radius)/.72).astype(np.float32)


def detail_preferences():
    skin = polygon([(1021,291),(1051,280),(1080,308),(1115,258),
                    (1165,252),(1210,255),(1221,294),(1203,340),
                    (1187,388),(1140,426),(1103,414),(1063,394),
                    (1039,373),(1014,337)],4)
    left_eye = ellipse_mask(1049,325,24,11)
    right_eye = ellipse_mask(1175,278,25,12)
    return 1-skin*(1-np.maximum(left_eye,right_eye))


def crisp_luminance(rgb,alpha,preference):
    """Give selected opaque artwork a small luminance-only edge boost."""
    # A two-pixel inward guard keeps translucent wisps and wings free of halos.
    opaque = ease((alpha-.974)/.026)
    inside = cv.erode(opaque,np.ones((3,3),np.uint8))
    weights = inside*preference
    bounds = cv.boundingRect(np.uint8(weights>.004))
    x,y,w,h = bounds
    if w<=0 or h<=0:
        return
    roi = rgb[y:y+h,x:x+w]
    weights = weights[y:y+h,x:x+w]
    lab = cv.cvtColor(np.ascontiguousarray(np.clip(roi,0,1)),cv.COLOR_BGR2Lab)
    l = lab[:,:,0].copy()
    blur = cv.GaussianBlur(l,(0,0),.68)
    detail = l-blur
    gate = ease((np.abs(detail)-.57)/1.65)
    diff = np.clip(detail*.29,-1.08,1.08)*gate*weights
    keep = np.ones((3,3),np.uint8)
    lab[:,:,0] = np.minimum(np.maximum(l+diff,cv.erode(l,keep)),cv.dilate(l,keep))
    # LAB a/b are left as measured; skip a round trip where L did not change.
    changed = np.abs(lab[:,:,0]-l)>.015
    np.copyto(roi,cv.cvtColor(lab,cv.COLOR_Lab2BGR),where=changed[:,:,None])



class Film:
    def __init__(self,art,masters,width,height,font_path):
        self.w,self.h = width,height
        def load(path):
            img = cv.imdecode(np.fromfile(path,np.uint8),cv.IMREAD_COLOR)
            if img is None:
                raise ValueError(f'Unreadable art: {path}')
            return img
        original = load(art/'settle.png')
        if original.shape[:2]!=(RIG_H,RIG_W):
            raise ValueError('Original matte reference must be 1672 × 941')
        shut,awake,base = [ArtImage(load(masters/f'{name}.png'))
                           for name in ('anticipation','awaken','settle')]
        for cel in (shut,awake,base):
            w,h = cel.pixels.shape[1],cel.pixels.shape[0]
            if w<3840 or h<2160 or abs(w/h-RIG_W/RIG_H)>.003:
                raise ValueError(f'Master must be at least 3840 × 2160 and aligned to the rig: {w}x{h}')
        self.scenery = master_foreground(base,original)
        l,t,r,b = base.bounds((984,218,1243,419))
        self.base = FaceTile(self.scenery[t:b,l:r].copy(),(l,t),base)
        self.subject_detail = detail_preferences()
        glints = [(1051,323),(1168,277)]
        self.eyelids = [Eyelid(spec,base,shut,light) for spec,light in zip(EYES,glints)]
        self.mouth = Mouth(base,shut,awake)
        self.mouth_rest = self.base.copy()
        self.mouth.paint(self.mouth_rest,0)
        self.mouth_awake = self.base.copy()
        self.mouth.paint(self.mouth_awake,0,1)
        self.brows = [FaceMovement(base,(1033,284),(15,7)),
                      FaceMovement(base,(1135,246),(16,8))]
        self.cheeks = [FaceMovement(base,(1080,363),(25,19)),
                       FaceMovement(base,(1177,315),(22,18))]
        self.eyes_open = self.mouth_awake.copy()
        for lid in self.eyelids:
            lid.paint(self.eyes_open,1,0,0,1)
        self.word = self.make_word(font_path)
        self.dots = [
            # x, y, radius, intensity, depth
            (.115,.171,.020,.060,.25),(.270,.107,.031,.075,.40),(.375,.249,.014,.065,.23),
            (.425,.073,.012,.055,.46),(.478,.417,.023,.068,.43),(.197,.408,.021,.074,.70),
            (.066,.507,.038,.055,.83),(.389,.490,.013,.044,.21),(.092,.277,.010,.068,.33),
            (.526,.219,.027,.069,.84),(.739,.112,.026,.053,.36),(.832,.203,.016,.066,.59),
            (.958,.305,.019,.062,.63),(.282,.315,.009,.072,.38),(.315,.564,.015,.035,.68),
            (.592,.139,.008,.091,.54),(.473,.310,.008,.060,.27),(.142,.621,.027,.052,.75),
            (.151,.337,.0024,.10,.3),(.229,.225,.0014,.12,.2),(.334,.148,.0015,.09,.2),
            (.456,.204,.0015,.08,.17),(.322,.423,.0017,.12,.4),(.521,.283,.0015,.09,.72),
            (.104,.569,.0018,.10,.3),(.680,.078,.0016,.10,.35),(.899,.131,.0017,.12,.58),
        ]
        u,v = np.meshgrid(np.linspace(0,1,RIG_W,dtype=np.float32),
                          np.linspace(0,1,RIG_H,dtype=np.float32))
        violet = np.exp(-(((u-.56)/.49)**2+((v-.41)/.71)**2))*13
        plum = np.exp(-(((u-.23)/.42)**2+((v-.75)/.60)**2))*8
        sky = np.dstack((32+3.1*v+1.65*violet+.52*plum,
                         17+2.9*v+.55*violet+.06*plum,
                         22+3.1*v+.93*violet+plum))
        self.sky = np.uint16(sky*257+.5)
        self.dither = np.tile(np.float32([[-.40,.16,-.24,.34],[.24,-.14,.43,-.06],
                                        [-.18,.38,-.33,.12],[.47,-.02,.20,-.45]]),
                             ((height+3)//4,(width+3)//4))[:height,:width]/1023

    def make_word(self, font_path):
        font = ImageFont.truetype(str(font_path), 107)
        text = 'Codex'
        spacing = 8
        width = round(sum(font.getlength(letter) for letter in text)+spacing*(len(text)-1))
        bmp = Image.new('L',(width+38,112))
        pen = ImageDraw.Draw(bmp)
        x = 19
        for char in text:
            pen.text((x,91),char,255,font=font,anchor='ls')
            x += font.getlength(char)+spacing
        return np.asarray(bmp,dtype=np.float32)/255

    def character(self,t):
        if t>=5.78:
            return self.base
        if 2.20<=t<3.10 or 3.32<=t<=4.40:
            return self.eyes_open
        progress = smoother((t-1.15)/.50)
        # A fast closing phase and slower reopening, each eased at the turning point.
        blink = ramp(t,3.10,3.174)*(1-ramp(t,3.174,3.32))
        opening = min(progress,1-.85*blink)
        smile = ramp(t,4.40,5.30)
        animation = ramp(t,4.40,5.18)*(1-ramp(t,5.26,5.78))
        # Restore the original opening mouth while keeping the current smile cue.
        wake = ramp(t,1.28,2.20)
        if smile<=0 and wake<=0:
            base = self.mouth_rest.copy()
        elif smile<=0 and wake>=1:
            base = self.mouth_awake.copy()
        else:
            base = self.base.copy()
            if smile<1:
                self.mouth.paint(base,smile,wake)
        breath = .22*math.sin(t*math.pi/1.2)*(1-ramp(t,1.05,1.20))
        focus = ramp(t,1.45,1.85)
        for lid in self.eyelids:
            lid.paint(base,opening,smile,1.08*animation,focus,breath)
        lift = ramp(t,1.15,1.52)*(1-ramp(t,1.58,1.83))
        for brow in self.brows:
            brow.paint(base,1.05*lift-.42*animation)
        for cheek in self.cheeks:
            cheek.paint(base,1.24*animation,.075*animation)
        return base

    def camera(self,t):
        # No individual body part, hair strand, or ornament has a displacement field.
        pull = ramp(t,1.88,4.52)
        late = max(t-4.0,0)/2.2
        float_out = 1-math.exp(-late)*(1+late)
        zoom = 1.63-.045*ramp(t,0,1.9)-.530*pull-.024*float_out
        zoom += .0028*math.sin(t*1.68+.32)
        cx = RIG_W*(.668-.161*pull-.002*float_out)+1.45*math.sin(t*.92)
        cy = RIG_H*(.382+.103*pull+.003*float_out)+1.55*math.sin(t*1.08+.24)
        sx,sy = zoom*self.w/RIG_W,zoom*self.h/RIG_H
        matrix = np.float32([[sx,0,self.w/2-cx*sx],[0,sy,self.h/2-cy*sy]])
        return matrix,zoom

    def glow(self, layer, x, y, radius, weight):
        if weight<=0:
            return
        l,r = max(0,math.floor(x-4*radius)),min(self.w,math.ceil(x+4*radius))
        top,b = max(0,math.floor(y-4*radius)),min(self.h,math.ceil(y+4*radius))
        if r<=l or b<=top:
            return
        u = (np.arange(l,r,dtype=np.float32)[None,:]-x)/radius
        v = (np.arange(top,b,dtype=np.float32)[:,None]-y)/radius
        layer[top:b,l:r] += weight*np.exp(-.5*(u*u+v*v))

    def lighting(self,rgb,t,mat,zoom,*,backdrop,foreground=None):
        def position(u,v):
            return u*RIG_W*mat[0,0]+mat[0,2],v*RIG_H*mat[1,1]+mat[1,2]
        light = np.zeros((self.h,self.w),np.float32)
        if backdrop:
            for i,(u,v,r,level,depth) in enumerate(self.dots):
                x,y = position(u+(zoom-1)*depth*.039+.006*math.sin(t*.41+i),
                               v-t*.0035*depth+(zoom-1)*depth*.019)
                self.glow(light,x,y,r*self.w*zoom,level*(.83+.17*math.sin(t*.63+i)))
            rgb += light[:,:,None]*np.float32([.73,.50,.77])
            return
        if t<4.05:
            return

        power = ramp(t,4.05,4.82)*(.91+.09*math.sin(3.8*t-.8))
        u,v=.242,.553-.002*math.sin(t*2.27)
        x,y=position(u,v)
        for radius,level in ((.050,.12),(.024,.17),(.010,.20),(.0041,.33),(.00155,.45)):
            self.glow(light,x,y,radius*self.w*zoom,power*level)
        for i in range(5):
            phase=i*2.39996+t*.23
            dist=.018+.004*i
            x,y=position(u+dist*math.cos(phase),v+dist*.83*math.sin(phase))
            self.glow(light,x,y,.0013*self.w*zoom,power*(.1+.05*math.sin(t*2+i)))
        # The palm core keeps its bloom. Outside the bright core, opaque hair
        # and silk receive only a little spill; haze never comes from pale hair.
        near_core = ease((light-.40)/.53)
        transmission = 1-foreground*(1-(.22+.78*near_core))
        rgb += (light*transmission)[:,:,None]*np.float32([.91,.76,.96])
        appear = progressive_glow(float(np.clip((t-4.158)/.72,0,1)))
        if appear<=0:
            return
        self.title(rgb,t,mat,*position(.241,.442),appear)

    def title(self,rgb,t,matrix,x,y,opacity):
        # One linear-light cold-white source. The antialiasing image is coverage only.
        scale = matrix[0,0]
        fw,fh = self.word.shape[1],self.word.shape[0]
        x -= fw*scale/2
        y += ((1-opacity)**2*19-62)*scale
        l,top = max(0,math.floor(x-24*scale)),max(0,math.floor(y-22*scale))
        r,bottom = min(self.w,math.ceil(x+(fw+24)*scale)),min(self.h,math.ceil(y+(fh+22)*scale))
        if r<=l or bottom<=top:
            return
        placement = np.float32([[scale,0,x-l],[0,scale,y-top]])
        ink = np.clip(cv.warpAffine(self.word,placement,(r-l,bottom-top),flags=cv.INTER_CUBIC),0,1)
        halo = cv.GaussianBlur(ink,(0,0),max(1,5.2*scale))
        roi = rgb[top:bottom,l:r]
        original = np.clip(roi,0,1)
        linear = np.where(original<=.04045,original/12.92,((original+.055)/1.055)**2.4)
        linear += (halo*(.046+.006*math.sin(t*3.5))*opacity)[:,:,None]*np.float32([1,.65,.89])
        shade = np.linspace(0,1,bottom-top,dtype=np.float32)[:,None,None]
        ice = np.float32([.985,.963,.984]) + shade*np.float32([-.028,-.095,-.061])
        sweep = np.exp(-((np.arange(l,r,dtype=np.float32)[None,:]-x-fw*scale*opacity)/(fw*scale*.27))**2)
        a = (ink*opacity*(.96+.035*sweep))[:,:,None]
        linear += np.maximum(ice-linear,0)*a
        linear = np.clip(linear,0,1)
        roi[:] = np.where(linear<=.0031308,12.92*linear,1.055*linear**(1/2.4)-.055)

    def foreground_view(self,t,matrix):
        tile = self.character(t)
        sx,sy = tile.art.scale
        sub = 2
        master_matrix = np.zeros_like(matrix)
        master_matrix[:,:2] = matrix[:,:2]*(np.float32([sub/sx,sub/sy])[None,:])
        origin_shift = np.float32([.5/sx-.5,.5/sy-.5])
        master_matrix[:,2] = sub*(matrix[:,2]+matrix[:,:2]@origin_shift+.5)-.5
        wh = sub*self.w,sub*self.h
        canvas = cv.warpAffine(self.scenery,master_matrix,wh,flags=cv.INTER_LINEAR,
                               borderMode=cv.BORDER_REPLICATE)
        ox,oy = tile.origin
        th,tw = tile.pixels.shape[:2]
        loc = master_matrix[:,:2]
        shift = master_matrix[:,2]
        lo = np.ceil(loc@np.float32([ox+3,oy+3])+shift).astype(int)
        hi = np.floor(loc@np.float32([ox+tw-4,oy+th-4])+shift).astype(int)+1
        l,t0 = np.clip(lo,[0,0],wh)
        r,b = np.clip(hi,[0,0],wh)
        if l<r and t0<b:
            tile_camera = master_matrix.copy()
            tile_camera[:,2] += loc@np.float32([ox,oy])-np.float32([l,t0])
            patch = cv.warpAffine(tile.pixels,tile_camera,(r-l,b-t0),
                                  flags=cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE)
            canvas[t0:b,l:r] = patch
        return cv.resize(canvas,(self.w,self.h),interpolation=cv.INTER_AREA)

    def render(self,t):
        matrix,z = self.camera(t)
        size = (self.w,self.h)
        rgba = self.foreground_view(t,matrix)
        bg = cv.warpAffine(self.sky,matrix,size,flags=cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE)
        rgb = rgba[:,:,:3].astype(np.float32)/65535
        sky = bg.astype(np.float32)/65535
        alpha = rgba[:,:,3].astype(np.float32)/65535
        self.lighting(sky,t,matrix,z,backdrop=True)
        rgb += sky*(1-alpha[:,:,None])
        pref = cv.warpAffine(self.subject_detail,matrix,size,flags=cv.INTER_LINEAR,
                             borderMode=cv.BORDER_REPLICATE)
        crisp_luminance(rgb,alpha,pref)
        self.lighting(rgb,t,matrix,z,backdrop=False,foreground=alpha)
        gain = .97+.03*ramp(t,0,1.05)-.075*ramp(t,7.05,7.59)
        return np.uint16(np.clip(rgb*gain+self.dither[:,:,None],0,1)*65535+.5)


def write_image(path, image, quality=96):
    if path.suffix=='.jpg':
        frame = np.uint8(np.rint(image/257))
        data = cv.imencode('.jpg',frame,[cv.IMWRITE_JPEG_QUALITY,quality])[1]
    else:
        data = cv.imencode('.png',image,[cv.IMWRITE_PNG_COMPRESSION,4])[1]
    data.tofile(path)


def encode(movie, directory, first_frame=0, last_frame=round(FPS*LENGTH)):
    file = directory/'Codex.mp4'
    cmd = [
        'ffmpeg','-hide_banner','-loglevel','error','-y','-filter_threads','2',
        '-f','rawvideo','-pix_fmt','bgr48le','-video_size',f'{movie.w}x{movie.h}',
        '-framerate',str(FPS),'-i','pipe:0','-an',
        '-vf','format=gbrp16le,zscale=matrix=709:range=limited:dither=error_diffusion,format=yuv420p',
        '-c:v','libx264','-crf','12','-preset','slow','-profile:v','high','-level:v','4.2',
        '-threads','4','-x264-params','aq-mode=3:aq-strength=1.05:deblock=-1,-1','-g','120',
        '-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709',
        '-movflags','+faststart',str(file),
    ]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as enc:
        for i in range(first_frame,last_frame):
            t = i/FPS
            frame = movie.render(t)
            if i==0:
                write_image(directory/'poster.jpg',frame)
            if i==round(FPS*LENGTH)-1:
                write_image(directory/'tail.jpg',frame)
            enc.stdin.write(frame.tobytes())
            if i%30==0:
                print(f'Rendered {i:03d}/{round(FPS*LENGTH)}',flush=True)
        enc.stdin.close()
        status = enc.wait()
    if status!=0:
        raise RuntimeError(f'FFmpeg exited with code {status}')
    for t in SAMPLES if first_frame==0 and last_frame==round(FPS*LENGTH) else ():
        subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y',
                        '-ss',f'{t:.2f}','-i',str(file),'-frames:v','1',
                        str(directory/f'{t:.2f}s.png')],check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('art',type=Path)
    parser.add_argument('masters',type=Path)
    parser.add_argument('out',type=Path)
    parser.add_argument('--font',type=Path,default=Path('C:/Windows/Fonts/BASKVILL.TTF'))
    parser.add_argument('--preview',type=float,nargs='+')
    parser.add_argument('--frames',type=int,nargs=2,metavar=('START','END'))
    args = parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    cv.setNumThreads(4)
    size = (960,540) if args.preview else (1920,1080)
    movie = Film(args.art,args.masters,*size,args.font)
    if args.preview:
        for t in args.preview:
            write_image(args.out/f'preview-{t:.2f}.jpg',movie.render(t),96)
    else:
        limits = args.frames or (0,round(FPS*LENGTH))
        if not 0<=limits[0]<limits[1]<=round(FPS*LENGTH):
            parser.error('Frame range is outside the film')
        encode(movie,args.out,*limits)


if __name__=='__main__':
    main()
