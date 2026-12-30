"""Area footprints on the 5ft grid. The source defines circles, cones and 5ft-wide lines.
Size footprints are explicit lab assumptions rather than additional production rules.
"""
from math import hypot
SIZES={'Tiny':2.5,'Small':5,'Medium':5,'Large':10,'Huge':15,'Gargantuan':20}

def footprint(p,size='Medium'):
    r=SIZES.get(size,5)/2
    return [(p[0]-r,p[1]-r),(p[0]+r,p[1]-r),(p[0]+r,p[1]+r),(p[0]-r,p[1]+r)]

def circle_intersects(center,p,radius,size='Medium'):
    r=SIZES.get(size,5)/2
    # Square footprint, ground-plane circle; elevation uses spherical cross-section as a lab convention.
    dx=max(0,abs(center[0]-p[0])-r);dy=max(0,abs(center[1]-p[1])-r);dz=center[2]-p[2]
    return dx*dx+dy*dy+dz*dz<=radius*radius

def polygon_intersects(a,b):
    for poly in (a,b):
        for i,(x,y) in enumerate(poly):
            x2,y2=poly[(i+1)%len(poly)];nx,ny=y-y2,x2-x
            if nx==ny==0:continue
            pa=[u*nx+v*ny for u,v in a];pb=[u*nx+v*ny for u,v in b]
            if max(pa)<min(pb) or max(pb)<min(pa):return False
    return True

def directional_intersects(origin,toward,p,length,kind,size='Medium'):
    dx,dy=toward[0]-origin[0],toward[1]-origin[1];d=hypot(dx,dy)
    if d==0 or p[2]!=origin[2]:return False
    dx/=d;dy/=d;nx,ny=-dy,dx;w=length/2 if kind=='cone' else 2.5
    x,y=origin[:2];ex,ey=x+dx*length,y+dy*length
    poly=[(x,y),(ex+nx*w,ey+ny*w),(ex-nx*w,ey-ny*w)] if kind=='cone' else [(x+nx*w,y+ny*w),(ex+nx*w,ey+ny*w),(ex-nx*w,ey-ny*w),(x-nx*w,y-ny*w)]
    return polygon_intersects(poly,footprint(p,size))
