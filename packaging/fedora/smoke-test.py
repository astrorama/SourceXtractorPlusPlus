"""Exercise the installed SourceXtractor++ RPM without a Litmus checkout."""

import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from astropy.io import fits
from astropy.table import Table
from astropy.wcs import WCS


FIT_CONFIG = """\
from sourcextractor.config import (
    ConstantParameter, ExponentialModel, MeasurementGroup, add_model,
    add_output_column, get_flux_parameter, get_pos_parameters, load_fits_images,
    set_engine, set_max_iterations, use_iterative_fitting,
)

set_engine("levmar")
use_iterative_fitting(True)
set_max_iterations(30)
group = MeasurementGroup(load_fits_images("image.fits", "psf.fits"))
x, y = get_pos_parameters()
flux = get_flux_parameter()
add_model(group, ExponentialModel(x, y, flux, ConstantParameter(3), ConstantParameter(1), ConstantParameter(0)))
add_output_column("fit_x", x)
add_output_column("fit_y", y)
add_output_column("fit_flux", flux)
"""


def make_image(path):
    """Write a small image with isolated sources and a valid celestial WCS."""
    y, x = np.indices((128, 128))
    image = np.random.default_rng(5).normal(100, 1, x.shape)
    for center_x, center_y in [(32, 32), (96, 32), (32, 96), (96, 96)]:
        radius = np.hypot(x - center_x, y - center_y)
        image += 200 * np.exp(-radius / 2)

    wcs = WCS(naxis=2)
    wcs.wcs.crpix = [64, 64]
    wcs.wcs.crval = [150, 2]
    wcs.wcs.cdelt = [-0.0001, 0.0001]
    wcs.wcs.ctype = ["RA---TAN", "DEC--TAN"]
    fits.writeto(path, image.astype(np.float32), wcs.to_header())


def extract(directory, threads):
    """Fit the same sources with the requested number of worker threads."""
    output = f"catalog-{threads}.fits"
    subprocess.run(
        [
            "sourcextractor++",
            "--detection-image=image.fits",
            "--detection-threshold=5",
            "--python-config-file=fit.py",
            "--output-properties=SourceIDs,PixelCentroid,FlexibleModelFitting",
            f"--thread-count={threads}",
            f"--output-catalog-filename={output}",
        ],
        cwd=directory,
        check=True,
    )
    catalog = Table.read(directory / output)
    catalog.sort(["fit_y", "fit_x"])
    if len(catalog) != 4 or not np.all(np.isfinite(catalog["fit_flux"]) & (catalog["fit_flux"] > 0)):
        raise ValueError(f"Expected four positive, finite Levmar fluxes, got {catalog}")
    if not np.all(catalog["fmf_iterations"] > 0):
        raise ValueError(f"Some sources did not run a Levmar fit: {catalog}")
    return catalog


if __name__ == "__main__":
    subprocess.run(["sourcextractor++", "--version"], check=True)
    properties = subprocess.check_output(["sourcextractor++", "--list-output-properties"], text=True)
    if "MLMeasurement" not in properties:
        raise ValueError("The ONNX measurement plugin is missing")
    with TemporaryDirectory(prefix="sourcextractor-rpm-") as temporary_directory:
        directory = Path(temporary_directory)
        make_image(directory / "image.fits")
        psf = np.zeros((5, 5), dtype=np.float32)
        psf[2, 2] = 1
        fits.writeto(directory / "psf.fits", psf)
        (directory / "fit.py").write_text(FIT_CONFIG, encoding="utf-8")
        serial = extract(directory, 1)
        parallel = extract(directory, 4)
        for column in ("fit_x", "fit_y", "fit_flux"):
            np.testing.assert_allclose(serial[column], parallel[column], rtol=1e-5, atol=1e-5)
    print("ONNX plugin registered and four Levmar fits agree between one and four threads.")
