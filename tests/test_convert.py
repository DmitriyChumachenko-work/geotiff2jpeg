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


def _tif(path, count=3, crs="EPSG:32642"):
    import numpy as np
    import rasterio
    path.parent.mkdir(exist_ok=True)
    with rasterio.open(path, "w", driver="GTiff", width=32, height=32, count=count, dtype="uint8", crs=crs,
                       transform=rasterio.transform.from_origin(500000, 5600000, 10, 10)) as dst:
        dst.write(np.random.default_rng(0).integers(1, 255, (count, 32, 32)).astype("uint8"))
    return path


def test_bands_are_checked(tmp_path):
    import pytest
    path = _tif(tmp_path / "a.tif")
    for bands in ((4, 3, 2), (1, 2), (0, 1, 2)):
        with pytest.raises(ValueError, match="choose 1 or 3 bands"):
            to_jpeg(path, tmp_path / "a", bands=bands)
        with pytest.raises(ValueError, match="choose 1 or 3 bands"):
            to_kmz(path, tmp_path / "a", bands=bands)
    assert to_jpeg(_tif(tmp_path / "grey.tif", count=1), tmp_path / "grey").exists()


def test_kmz_name_and_crs(tmp_path):
    import xml.etree.ElementTree as ET
    import zipfile
    import pytest
    kmz = to_kmz(_tif(tmp_path / "a & b.tif"), tmp_path / "a & b")
    ET.fromstring(zipfile.ZipFile(kmz).read("doc.kml"))
    with pytest.raises(ValueError, match="no CRS"):
        to_kmz(_tif(tmp_path / "n.tif", crs=None), tmp_path / "n")


def test_old_prj_is_removed(tmp_path):
    to_jpeg(_tif(tmp_path / "p.tif"), tmp_path / "p")
    assert (tmp_path / "p.prj").exists()
    to_jpeg(_tif(tmp_path / "p.tif", crs=None), tmp_path / "p")
    assert not (tmp_path / "p.prj").exists()


def test_cli_keeps_files_with_the_same_name_and_goes_on_after_an_error(tmp_path, capsys):
    from geotiff2jpeg.cli import main
    _tif(tmp_path / "in1" / "s.tif"), _tif(tmp_path / "in2" / "s.tif"), _tif(tmp_path / "in2" / "t.tif", crs=None)
    code = main([str(tmp_path / "in1"), str(tmp_path / "in2"), "-o", str(tmp_path / "out"), "--kmz"])
    assert code == 1 and "t.tif" in capsys.readouterr().err
    assert {p.stem for p in (tmp_path / "out").glob("*.kmz")} == {"in1_s", "in2_s"}


def test_internal_mask_is_respected(tmp_path):
    path = tmp_path / "masked.tif"
    data = np.full((3, 40, 60), 100, dtype="uint16")
    data[:, :, 30:] = 60000  # garbage under the mask
    data[:, 20:, :30] = 300
    with rasterio.Env(GDAL_TIFF_INTERNAL_MASK=True):
        with rasterio.open(path, "w", driver="GTiff", width=60, height=40, count=3, dtype="uint16",
                           crs="EPSG:32642", transform=from_origin(600000, 5670000, 10, 10)) as dst:
            dst.write(data)
            m = np.full((40, 60), 255, dtype="uint8")
            m[:, 30:] = 0
            dst.write_mask(m)
    out = to_jpeg(path, tmp_path / "m")
    with rasterio.open(out) as j:
        img = j.read(1).astype(int)
    assert img[:, 35:].max() <= 5           # masked half is black, not white
    assert img[25:, 5:25].mean() > 200      # the bright valid part keeps its contrast
    kmz = to_kmz(path, tmp_path / "m")
    assert kmz.exists()


@pytest.mark.parametrize("scale", [0, -1])
def test_bad_scale_is_refused(tif, tmp_path, scale):
    with pytest.raises(ValueError, match="scale"):
        to_jpeg(tif, tmp_path / "s", scale=scale)
