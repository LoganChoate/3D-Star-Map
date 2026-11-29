"""Draw the two checked Caloris regions from the rectified cameras and native DEM."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.cm import ScalarMappable
from matplotlib.colors import Normalize
from matplotlib.patches import Rectangle
import numpy as np


def load_data(cache, docs):
    imagery = json.loads((docs / "phase7-caloris-imagery.json").read_bytes())
    terrain = json.loads((docs / "phase7-caloris-elevation.json").read_bytes())
    # The rendering uses the exact NPY files checked by the numeric source receipts.
    data = {}
    for region in ("rim", "interior"):
        layers = []
        for name in ("bdr", "loi", "elevation"):
            path = (cache / "dem" / f"east-{region}-elevation.npy" if name == "elevation"
                    else cache / "imagery" / f"{name}-{region}.npy")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            expected = (terrain["windows"]["east-" + region]["metersNpySha256"] if name == "elevation"
                        else imagery["windows"][region][name.upper()]["npySha256"])
            if digest != expected:
                raise ValueError(f"{path.name} differs from the source receipt")
            array = np.load(path, allow_pickle=False)
            if name != "elevation":
                # Average the available 4x4 image samples for each display/terrain cell.
                blocks = array.reshape(512, 4, 512, 4)
                n = np.isfinite(blocks).sum(axis=(1,3))
                array = np.divide(np.nansum(blocks, axis=(1,3)), n, where=n>0,
                                  out=np.full(n.shape, np.nan))
            if array.shape != (512,512):
                raise ValueError(f"Unexpected display grid for {path.name}")
            layers.append(array)
        data[region] = layers
    return data


def footprint(cache, feature):
    path = cache / "rights" / f"caloris-{feature}.html"
    receipt = json.loads((cache / "rights/retrieval.json").read_bytes())
    if hashlib.sha256(path.read_bytes()).hexdigest() != receipt[path.name]["sha256"]:
        raise ValueError(f"Changed locator file: {path.name}")
    text = path.read_text(encoding="utf-8")
    control = re.search(r'<option label="MESSENGER Team" value="(\d+)"\s+selected', text).group(1)
    wkt = re.search(r'class="wkt wkt-' + control + r'".*?(MULTIPOLYGON.*?)\s*</td>',text,re.S).group(1)
    points = wkt.removeprefix("MULTIPOLYGON").strip().replace("(", "[").replace(")", "]")
    return json.loads(re.sub(r"(-?[\d.]+)\s+(-?[\d.]+)",r"[\1,\2]",points))


def plot(source, docs, output):
    data = load_data(source / "caloris",docs)
    regions = {"rim": (171,179,40,48), "interior": (167,175,28,36)}
    fig = plt.figure(figsize=(12.1, 10), facecolor="#101925")
    plt.rcParams.update({"text.color":"#f2f5f6","axes.labelcolor":"#c3cfda","xtick.color":"#c3cfda",
                         "ytick.color":"#c3cfda","font.family":"DejaVu Sans","font.size":9,
                         "axes.edgecolor":"#506172","axes.facecolor":"#152432"})
    fig.text(.075,.947,"Mercury’s Caloris Basin",fontsize=24,weight="bold")
    fig.text(.075,.903,"MESSENGER image brightness and surface elevation",fontsize=15)
    fig.text(.075,.865,"The same two windows are shown in all three columns. North is up.",fontsize=10,color="#c4d3df")
    loc = fig.add_axes([.77,.84,.19,.125]); loc.set_aspect(1 / math.cos(math.radians(32)))
    for feature, shade in (("planitia","#637685"),("montes","#8b9ba7")):
        for polygon in footprint(source, feature):
            for ring in polygon:
                x, y = np.asarray(ring).T
                loc.plot(x,y,color=shade,linewidth=.75)
    for key, label in (("rim","A"),("interior","B")):
        w,e,s,n = regions[key]
        loc.add_patch(Rectangle((w,s),e-w,n-s,facecolor="#67d7c24d",edgecolor="#83ebd6",linewidth=1))
        loc.text(e+1,(n+s)/2,label,va="center",fontsize=8,weight="bold",color="#9af1dd")
    loc.set(xlim=(137,190),ylim=(12,54),xticks=[],yticks=[],title="IAU named landforms")
    loc.title.set_fontsize(8)
    grid = fig.add_gridspec(2,3,left=.077,right=.966,top=.783,bottom=.193,wspace=.11,hspace=.31)
    samples = np.concatenate([a[np.isfinite(a)] for row in data.values() for a in row[:2]])
    lo,hi = np.percentile(samples,[1,99])
    heights = np.concatenate([row[2][np.isfinite(row[2])] for row in data.values()])
    norms = [Normalize(lo,hi),Normalize(lo,hi),Normalize(heights.min(),heights.max())]
    colors = [matplotlib.colormaps[k].with_extremes(bad="#b459a7") for k in ("gray","gray","cividis")]
    for row, (name, arrays) in enumerate(data.items()):
        west,east,south,north = regions[name]
        for col, layer in enumerate(arrays):
            ax = fig.add_subplot(grid[row,col])
            ax.imshow(layer,extent=(west,east,south,north),origin="upper",
                      aspect=1 / math.cos(math.radians((south+north)/2)),
                      cmap=colors[col],norm=norms[col],interpolation="nearest")
            if name == "rim" and col == 2:
                landmark = json.loads((docs / "phase7-caloris-alignment.json").read_bytes())["namedCraterContext"]
                ax.annotate(landmark["name"], landmark["centerEastNorthDeg"], xytext=(west+3.9,north-.8),
                            ha="center", color="white", fontsize=8,
                            bbox=dict(boxstyle="round,pad=.2",fc="#14202e",ec="none",alpha=.9),
                            arrowprops=dict(arrowstyle="->",color="white",lw=.7))
            ax.set_xticks([west+1,west+4,east-1]); ax.set_yticks([south+1,south+4,north-1])
            ax.tick_params(labelsize=8, length=3)
            if not row:
                ax.set_title(["Morphology mosaic","Low-incidence mosaic","Elevation"][col],pad=9,fontsize=12)
            if not col:
                ax.set_ylabel(["A   Northeastern rim\nLatitude (°N)","B   Eastern interior\nLatitude (°N)"][row])
            if row:
                ax.set_xlabel("Longitude (°E)")
    for i, box, label in [(0,[.13,.116,.36,.013],"Relative reflectance (I/F) near 750 nm"),
                           (2,[.57,.116,.31,.013],"Elevation (m) above the 2,439.4 km datum")]:
        c = fig.colorbar(ScalarMappable(norm=norms[i],cmap=colors[i]),cax=fig.add_axes(box),orientation="horizontal")
        c.ax.tick_params(labelsize=8); c.set_label(label,fontsize=9)
    fig.text(.075,.047,"Both image columns use one contrast stretch (1st–99th percentile of the two regions). Magenta marks missing data.",fontsize=9)
    fig.text(.075,.021,"Imagery: NASA / MESSENGER / Applied Coherent Technology / JHUAPL / ASU / Carnegie. Terrain: K. J. Becker et al. / USGS. Locator: IAU / USGS.",fontsize=8,color="#c3cfda")
    fig.savefig(output,dpi=150,facecolor=fig.get_facecolor())
    plt.close(fig)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path,help="Mercury source directory containing caloris/ and rights/")
    p.add_argument("output",type=Path)
    args = p.parse_args()
    plot(args.source,Path(__file__).resolve().parents[1]/"docs",args.output)
