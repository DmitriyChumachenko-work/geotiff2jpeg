import zipfile

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from geotiff2jpeg import stretch, to_jpeg, to_kmz
from geotiff2jpeg.cli import main


@pytest.fixture
def tif(tmp_path):
    path = tmp_path / "scene.tif"
    rng = np.random.default_rng(1)
    data = rng.integers(100, 4000, (4, 120, 160)).astype("uint16")
    data[:, :10, :] = 0  # nodata strip
    with rasterio.open(path, "w", driver="GTiff", width=160, height=120, count=4, dtype="uint16",
                       crs="EPSG:32642", transform=from_origin(600000, 5670000, 10, 10), nodata=0) as dst:
        dst.write(data)
    return path


def test_stretch_keeps_nodata_black():
    b = np.array([[0, 100, 200, 300]], dtype=float)
    s = stretch(b, nodata=0)
    assert s[0, 0] == 0 and s[0, 1:].min() >= 1 and s.max() == 255


def test_jpeg_world_file_matches_geotiff(tif, tmp_path):
    out = to_jpeg(tif, tmp_path / "o" , bands=(3, 2, 1))
    with rasterio.open(out) as j:
        assert j.count == 3 and (j.height, j.width) == (120, 160)
    a, d, b, e, cx, cy = map(float, out.with_suffix(".jgw").read_text().split())
    assert (a, e) == (10, -10) and (b, d) == (0, 0)
    assert (cx, cy) == (600005, 5669995)  # centre of upper-left pixel
    assert "UTM" in out.with_suffix(".prj").read_text()
    with rasterio.open(out) as j:  # GDAL picks up world file + aux.xml
        assert j.crs.to_epsg() == 32642 and j.transform.c == 600000


def test_scale_changes_pixel_size(tif, tmp_path):
    out = to_jpeg(tif, tmp_path / "small", scale=0.5)
    a, _, _, e, cx, cy = map(float, out.with_suffix(".jgw").read_text().split())
    assert (a, e) == (20, -20) and (cx, cy) == (600010, 5669990)


def test_kmz_has_overlay_in_degrees(tif, tmp_path):
    kmz = to_kmz(tif, tmp_path / "o")
    with zipfile.ZipFile(kmz) as z:
        assert {"doc.kml", "overlay.jpg"} <= set(z.namelist())
        kml = z.read("doc.kml").decode()
    north = float(kml.split("<north>")[1].split("<")[0])
    west = float(kml.split("<west>")[1].split("<")[0])
    assert 50 < north < 52 and 70 < west < 73


def test_cli_folder(tif, tmp_path):
    out = tmp_path / "out"
    assert main([str(tif.parent), "-o", str(out), "--kmz", "--scale", "0.5"]) == 0
    assert (out / "scene.jpg").exists() and (out / "scene.jgw").exists() and (out / "scene.kmz").exists()


def _mk(path, count, crs="EPSG:32642"):
    with rasterio.open(path, "w", driver="GTiff", width=40, height=30, count=count, dtype="uint16",
                       crs=crs, transform=from_origin(600000, 5670000, 10, 10)) as dst:
        dst.write(np.arange(1, count * 1200 + 1, dtype="uint16").reshape(count, 30, 40))
    return path


@pytest.mark.parametrize("count,bands", [(2, (1, 2, 3)), (4, (1, 2, 3, 4)), (1, (1, 2, 3))])
def test_any_band_count_gives_valid_jpeg(tmp_path, count, bands):
    out = to_jpeg(_mk(tmp_path / f"b{count}.tif", count), tmp_path / f"b{count}", bands=bands)
    with rasterio.open(out) as j:
        assert j.count == 3


def test_kmz_name_is_escaped(tmp_path):
    from xml.dom.minidom import parseString
    kmz = to_kmz(_mk(tmp_path / "a&b<c.tif", 3), tmp_path / "amp")
    parseString(zipfile.ZipFile(kmz).read("doc.kml"))  # raises if not well-formed


def test_kmz_without_crs_is_refused_and_prj_removed(tmp_path):
    src = _mk(tmp_path / "nocrs.tif", 3, crs=None)
    with pytest.raises(ValueError, match="coordinate system"):
        to_kmz(src, tmp_path / "nc")
    (tmp_path / "nc.prj").write_text("old")
    to_jpeg(src, tmp_path / "nc")
    assert not (tmp_path / "nc.prj").exists()


def test_same_names_in_different_folders_do_not_overwrite(tmp_path):
    for d in ("day1", "day2"):
        (tmp_path / d).mkdir()
        _mk(tmp_path / d / "scene.tif", 3)
    assert main([str(tmp_path / "day1"), str(tmp_path / "day2"), "-o", str(tmp_path / "out")]) == 0
    assert sorted(p.name for p in (tmp_path / "out").glob("*.jpg")) == ["day1_scene.jpg", "day2_scene.jpg"]
