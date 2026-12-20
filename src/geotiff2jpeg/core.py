"""GeoTIFF -> 8-bit JPEG with world file, .prj and optional KMZ ground overlay."""
from __future__ import annotations

import warnings
import zipfile
from xml.sax.saxutils import escape
from pathlib import Path

import numpy as np
import rasterio
from affine import Affine
from pyproj import CRS
from rasterio.enums import Resampling
from rasterio.errors import NotGeoreferencedWarning
from rasterio.warp import calculate_default_transform, reproject

warnings.filterwarnings("ignore", category=NotGeoreferencedWarning)  # JPEG is georeferenced by the side-car files


def stretch(band: np.ndarray, nodata=None, low: float = 2, high: float = 98) -> np.ndarray:
    """Percentile stretch of one band to uint8; nodata pixels become 0."""
    band = band.astype(np.float64)
    valid = np.isfinite(band)
    if nodata is not None:
        valid &= band != nodata
    out = np.zeros(band.shape, dtype=np.uint8)
    if not valid.any():
        return out
    lo, hi = np.percentile(band[valid], [low, high])
    if hi <= lo:
        hi = lo + 1
    scaled = np.clip((band - lo) / (hi - lo), 0, 1) * 254 + 1   # keep 0 for nodata
    out[valid] = scaled[valid].astype(np.uint8)
    return out


def _pick_bands(bands, count: int) -> list[int]:
    """Keep valid 1-based band numbers and return 1 (grey) or 3 (RGB) of them.

    JPEG holds only 1 or 3 channels, so 2 bands fall back to the first one and
    4+ bands are cut to the first three requested.
    """
    bands = [b for b in bands if 1 <= b <= count] or [1]
    if len(bands) >= 3:
        return bands[:3]
    return bands[:1]


def _read_rgb(src, bands, scale: float):
    h, w = max(1, int(src.height * scale)), max(1, int(src.width * scale))
    data = src.read(bands, out_shape=(len(bands), h, w), resampling=Resampling.average)
    t, sx, sy = src.transform, src.width / w, src.height / h
    transform = Affine(t.a * sx, t.b * sy, t.c, t.d * sx, t.e * sy, t.f)
    return data, transform


def _world_file(transform) -> str:
    # pixel size x, rotation y, rotation x, pixel size y, centre of upper-left pixel x, y
    a, b, c, d, e, f = transform.a, transform.b, transform.c, transform.d, transform.e, transform.f
    cx = c + a / 2 + b / 2
    cy = f + d / 2 + e / 2
    return "\n".join(f"{v:.10f}" for v in (a, d, b, e, cx, cy)) + "\n"


def to_jpeg(src_path, out_path, bands=(1, 2, 3), scale: float = 1.0,
            quality: int = 90, low: float = 2, high: float = 98) -> Path:
    """Write <out>.jpg plus <out>.jgw (world file) and <out>.prj, so GIS opens it in place."""
    out_path = Path(out_path).with_suffix(".jpg")
    with rasterio.open(src_path) as src:
        bands = _pick_bands(bands, src.count)
        data, transform = _read_rgb(src, bands, scale)
        rgb = np.stack([stretch(b, src.nodata, low, high) for b in data])
        if rgb.shape[0] == 1:
            rgb = np.repeat(rgb, 3, axis=0)
        profile = dict(driver="JPEG", width=rgb.shape[2], height=rgb.shape[1], count=3,
                       dtype="uint8", quality=quality)
        with rasterio.open(out_path, "w", **profile) as dst:
            dst.write(rgb)
        out_path.with_suffix(".jgw").write_text(_world_file(transform))
        prj = out_path.with_suffix(".prj")
        if src.crs:
            prj.write_text(CRS.from_user_input(src.crs.to_wkt()).to_wkt(version="WKT1_ESRI"))
        elif prj.exists():  # do not leave a .prj from an earlier run with another CRS
            prj.unlink()
        aux = out_path.with_name(out_path.name + ".aux.xml")
        if src.crs:  # GDAL/QGIS read the CRS from this side-car; ArcGIS reads .prj
            wkt = src.crs.to_wkt().replace("&", "&amp;").replace("<", "&lt;")
            aux.write_text(f"<PAMDataset>\n  <SRS>{wkt}</SRS>\n</PAMDataset>\n")
        elif aux.exists():
            aux.unlink()
    return out_path


def to_kmz(src_path, out_path, bands=(1, 2, 3), max_size: int = 2048,
           low: float = 2, high: float = 98) -> Path:
    """Reproject to WGS 84 and pack a JPEG ground overlay into a KMZ for Google Earth."""
    out_path = Path(out_path).with_suffix(".kmz")
    with rasterio.open(src_path) as src:
        if not src.crs:
            raise ValueError(f"{src_path}: no coordinate system, cannot place a KMZ overlay")
        bands = _pick_bands(bands, src.count)
        dst_t, w, h = calculate_default_transform(src.crs, "EPSG:4326", src.width, src.height, *src.bounds)
        k = min(1.0, max_size / max(w, h))
        w2, h2 = max(1, int(w * k)), max(1, int(h * k))
        dst_t = Affine(dst_t.a * w / w2, 0, dst_t.c, 0, dst_t.e * h / h2, dst_t.f)
        rgb = []
        for b in bands:
            arr = np.zeros((h2, w2), dtype=np.float64)
            reproject(rasterio.band(src, b), arr, dst_transform=dst_t, dst_crs="EPSG:4326",
                      resampling=Resampling.bilinear, dst_nodata=0, src_nodata=src.nodata)
            rgb.append(stretch(arr, 0, low, high))
        if len(rgb) == 1:
            rgb *= 3
    tmp = out_path.with_suffix(".overlay.jpg")
    with rasterio.open(tmp, "w", driver="JPEG", width=w2, height=h2, count=3, dtype="uint8") as dst:
        dst.write(np.stack(rgb))
    west, north = dst_t.c, dst_t.f
    east, south = west + dst_t.a * w2, north + dst_t.e * h2
    name = escape(Path(src_path).stem)
    kml = f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><GroundOverlay>
<name>{name}</name><Icon><href>overlay.jpg</href></Icon>
<LatLonBox><north>{north}</north><south>{south}</south><east>{east}</east><west>{west}</west></LatLonBox>
</GroundOverlay></kml>
"""
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("doc.kml", kml)
        z.write(tmp, "overlay.jpg")
    tmp.unlink()
    aux = tmp.with_name(tmp.name + ".aux.xml")
    if aux.exists():
        aux.unlink()
    return out_path
