"""Create a comparison plate from the verified Venus source arrays."""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.colors import Normalize
from matplotlib.patches import Circle
import numpy as np

from verify_venus_review import verify


def render(cache, output):
    report, radar, terrain, landmarks, clouds = verify(cache,output)
    plt.rcParams.update({"font.family":"DejaVu Sans","font.size":10,"text.color":"#ecf3f8",
                         "axes.labelcolor":"#bccddd","axes.edgecolor":"#556979",
                         "xtick.color":"#bccddd","ytick.color":"#bccddd","axes.facecolor":"#231b32"})
    fig = plt.figure(figsize=(12.8,8.75),facecolor="#101925")
    fig.text(.054,.94,"Venus from orbit",fontsize=26,weight="bold")
    fig.text(.055,.897,"Magellan surface maps and dated Akatsuki ultraviolet observations",fontsize=13,color="#c4d4e3")
    panels = fig.add_gridspec(2,3,left=.065,right=.98,bottom=.22,top=.842,wspace=.26,hspace=.57)
    radar_color = matplotlib.colormaps["gray"].with_extremes(bad="#372e48")
    height_color = matplotlib.colormaps["cividis"].with_extremes(bad="#372e48")
    cloud_color = matplotlib.colormaps["gray"].with_extremes(bad="#372e48")

    def height_key(ax,image,vertical_offset):
        slot=ax.inset_axes([.12,vertical_offset,.76,.06])
        bar=fig.colorbar(image,cax=slot,orientation="horizontal")
        bar.ax.tick_params(labelsize=8)
        bar.set_label("Elevation (km)",size=9)

    def world(ax,arr,extent,palette,title,scale):
        im=ax.imshow(arr,extent=extent,origin="upper",cmap=palette,interpolation="nearest",norm=scale)
        ax.set(xlim=(-180,180),ylim=(-90,90),xticks=[-180,-90,0,90,180],yticks=[-60,0,60],
               xlabel="Longitude (°E)")
        ax.set_title(title,fontsize=12,pad=8)
        ax.tick_params(labelsize=8)
        return im

    radar_norm=Normalize(25,225)
    elev_norm=Normalize(-2.5,10.5)
    for i,(src,palette,title,scale,step) in enumerate((
        (radar,radar_color,"Magellan radar",radar_norm,8),
        (terrain,height_color,"Magellan elevation",elev_norm,3),
    )):
        ax=fig.add_subplot(panels[0,i])
        data,_,info=src
        w,s,e,n=info["boundsWestSouthEastNorthDeg"]
        strip=data[::step,::step].astype(float)
        strip[strip==info["nodata"]]=np.nan
        if i:
            strip/=1000
        im=world(ax,strip,(w,e,s,n),palette,title,scale)
        if i:
            height_key(ax,im,-.45)
        else:
            ax.set_ylabel("Latitude (°N)")
        for name in ("mead","isabella"):
            lon,lat=report["terrain"]["landmarks"][name]["centerEastNorth"]
            lon=(lon+180)%360-180
            ax.plot(lon,lat,marker="o",markersize=3.5,color="#61e3d0")
            if name=="mead":
                ax.annotate("Mead",xy=(lon,lat),xytext=(lon+15,lat+20),fontsize=8,color="#a3f8e9",
                            arrowprops=dict(arrowstyle="-",color="#61e3d0",linewidth=.7))
    photo,elevation,half = landmarks["mead"]
    relief_norm=Normalize(-.7,1.25)
    for i,(arr,palette,norm,title) in enumerate(((photo,radar_color,radar_norm,"Mead in radar"),
                                                (elevation/1000,height_color,relief_norm,"Mead in elevation"))):
        ax=fig.add_subplot(panels[1,i])
        im=ax.imshow(arr,extent=(-half,half,-half,half),origin="lower",norm=norm,cmap=palette,interpolation="nearest")
        ax.add_patch(Circle((0,0),135,fill=False,edgecolor="#78e6d2",ls=(0,(3,3)),linewidth=.8,alpha=.8))
        ax.set(title=title,xlabel="East of center (km)",xticks=[-200,0,200],yticks=[-200,0,200])
        if i:
            height_key(ax,im,-.305)
        else:
            ax.set_ylabel("North of center (km)")
        ax.tick_params(labelsize=8)

    good = sorted((c for c in clouds if c[0]["passesReviewCheck"]),key=lambda c:c[0]["screenedFootprintAreaFraction"],reverse=True)
    for row,(entry,values,_) in enumerate(good[:2]):
        ax=fig.add_subplot(panels[row,2])
        coast=np.roll(values,values.shape[1]//2,axis=1)[::-1]
        useful=coast[np.isfinite(coast)]
        scaled=Normalize(*np.percentile(useful,[3,97]))
        world(ax,coast,(-180,180,-90,90),cloud_color,"Akatsuki 365 nm · "+entry["observationUtc"][:10],scaled)
        ax.set_xlabel(f"Longitude (°E) · {entry['screenedFootprintAreaFraction']:.1%} screened coverage",fontsize=9)
    fig.text(.055,.065,"Purple marks missing or screened cells. The circle shows the IAU catalog diameter of Mead. Each cloud frame has its own contrast stretch.",fontsize=9)
    fig.text(.055,.031,"Clouds: Murakami et al. (2025), ISAS/JAXA DARTS, CC BY 4.0  ·  Terrain: Magellan Team / USGS Astrogeology  ·  Landmark: IAU / USGS",
             fontsize=8,color="#b8cbdc")
    fig.savefig(output/"phase7-venus-source-comparison.png",dpi=145,facecolor=fig.get_facecolor())
    plt.close(fig)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    render(args.cache,args.output)
