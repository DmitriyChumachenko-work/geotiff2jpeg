# geotiff2jpeg

**Turn heavy satellite GeoTIFFs into light, georeferenced JPEGs and Google Earth KMZ files in
one command.** Useful when a client, a report or a field team needs to see the imagery, not to
process it: a 290 MB Sentinel-2 scene becomes a few-MB JPEG that still opens in the right place
in QGIS, ArcGIS or Google Earth.

For every input it writes:

| File | What it is |
|---|---|
| `scene.jpg` | 8-bit RGB, percentile stretch (2–98 % by default), nodata stays black |
| `scene.jgw` | world file: pixel size and position, so GIS places the JPEG correctly |
| `scene.prj` | coordinate system of the source (ESRI WKT, read by ArcGIS) |
| `scene.jpg.aux.xml` | the same CRS for GDAL and QGIS |
| `scene.kmz` | optional: reprojected to WGS 84 and packed as a Google Earth ground overlay |

![Sentinel-2 preview of Astana](docs/astana_preview.jpg)

*Sentinel-2 L2A true colour, tile 42UXB, 12 July 2024, 1200×1200 px crop of Astana, exported at
half size (20 m pixels). Contains modified Copernicus Sentinel data 2024.*

## Install

```bash
pip install -e .            # Python 3.9+
pip install -e .[test] && pytest
```

## Use

```bash
# one scene, full resolution
geotiff2jpeg scene.tif -o out/

# a whole folder, quarter-size previews plus KMZ, 4 processes
geotiff2jpeg D:/scenes/ -o previews/ --scale 0.25 --kmz -j 4

# Sentinel-2 or Landsat stack: choose bands for R G B (1-based)
geotiff2jpeg stack.tif --bands 4 3 2 --stretch 1 99
```

Notes: a JPEG holds 1 or 3 channels, so a 2-band file is written as grey (first band) and
more than 3 requested bands are cut to the first three. Files with the same name in different
folders get the folder name added (`day1_scene.jpg`). A file with no coordinate system still
gets a JPEG but no KMZ, and one bad file is reported without stopping the batch.

From Python:

```python
from geotiff2jpeg import to_jpeg, to_kmz
to_jpeg("scene.tif", "out/scene", bands=(1, 2, 3), scale=0.5)
to_kmz("scene.tif", "out/scene")
```

The demo above (1200×1200 px, JPEG + KMZ) converts in under a second.

## Notes

- Downscaling uses average resampling, so previews stay smooth instead of aliased.
- The world file stores the centre of the upper-left pixel, as the format requires; tests check
  it against the source GeoTIFF.
- KMZ overlays are limited to 2048 px on the long side by default (`--kmz-size`), which Google
  Earth handles well.

## License

MIT
