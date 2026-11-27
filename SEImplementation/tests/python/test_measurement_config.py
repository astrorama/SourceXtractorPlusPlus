"""
Test the image loader functions and `MeasurementConfig` class.
"""

import numpy as np
import pytest
from _SourceXtractorPy import Aperture
from astropy.io import fits

from sourcextractor.config.measurement_config import MeasurementConfig, data_cube_slices
from sourcextractor.config.measurement_images import MeasurementImage
from sourcextractor.config.model_fitting import ConstantParameter, DependentParameter


@pytest.fixture
def config():
    return MeasurementConfig()


def ones(*dims):
    """An image of ones, with its dimensions in FITS order: width, height[, depth]"""
    return np.ones(dims[::-1], dtype=np.float32)


def planes(n, width=4, height=4):
    """n images of ones, for a MEF where only the number of HDUs matters"""
    return [ones(width, height)] * n


def write_mef(path, *images):
    """A FITS file with a dataless primary HDU and one image extension per array"""
    fits.HDUList([fits.PrimaryHDU()] + [fits.ImageHDU(image) for image in images]).writeto(path)
    return str(path)


@pytest.fixture
def single(tmp_path):
    return write_mef(tmp_path / 'single.fits', ones(4, 4))


@pytest.fixture
def other_single(tmp_path):
    return write_mef(tmp_path / 'other_single.fits', ones(4, 4))


@pytest.fixture(params=['load_fits_image', 'load_fits_data_cube'])
def three_images(request, tmp_path):
    """A loader and a file it reads as three measurement images: a MEF or a cube"""
    if request.param == 'load_fits_image':
        return request.param, write_mef(tmp_path / 'mef.fits', *planes(3))
    return request.param, write_mef(tmp_path / 'cube.fits', ones(4, 4, 3))


class TestMeasurementConfig:
    def test_list_of_images_without_psfs_or_weights(self, config, single,
                                                    other_single):
        """
        psfs and weights are documented as optional, including when images is
        a list
        """
        group = config.load_fits_images([single, other_single])
        assert len(group) == 2

    def test_list_of_images_with_weights_only(self, config, single, other_single):
        group = config.load_fits_images([single, other_single],
                                        weights=[single, other_single])
        assert len(group) == 2

    def test_mismatched_psfs_still_rejected(self, config, single, other_single):
        with pytest.raises(ValueError, match='psf'):
            config.load_fits_images([single, other_single], psfs=[single])

    def test_mismatched_weights_still_rejected(self, config, single, other_single):
        with pytest.raises(ValueError, match='weight'):
            config.load_fits_images([single, other_single], weights=[single])

    def test_a_single_image_is_not_a_list(self, config, single):
        group = config.load_fits_images(single)
        assert len(group) == 1

    @pytest.mark.parametrize('n_weights', [0, 1, 3, 4])
    def test_weight_hdu_counts(self, config, tmp_path, three_images, n_weights):
        """
        Weights used to be zipped against the images, silently dropping the
        images past the shorter list
        """
        loader, image = three_images
        weight = write_mef(tmp_path / 'weight.fits', *planes(n_weights))
        load = getattr(config, loader)

        if n_weights == 3:
            assert len(load(image, weight=weight)) == 3
        else:
            with pytest.raises(ValueError, match=f'contains {n_weights} image') as excinfo:
                load(image, weight=weight)
            message = str(excinfo.value)
            assert weight in message
            assert image in message
            assert '3 measurement image' in message
            assert not config.measurement_images

        shared_weight = write_mef(tmp_path / 'shared_weight.fits', ones(4, 4))
        mef = write_mef(tmp_path / 'image.fits', *planes(3))
        group = MeasurementConfig().load_fits_image(mef, weight=shared_weight, weight_hdu=1)
        assert [im.weight for im in group.images()] == [1, 1, 1]

    @pytest.mark.parametrize('weight_dims', [(4, 5, 1), (4, 5, 4), (6, 5, 3), (4, 6, 3), (4, 5, 3)])
    def test_weight_cube_dimensions(self, config, tmp_path, weight_dims):
        expected = (4, 5, 3)
        image = write_mef(tmp_path / 'cube.fits', ones(*expected))
        weight = write_mef(tmp_path / 'weight.fits', ones(4, 5), ones(*weight_dims))

        if weight_dims == expected:
            group = config.load_fits_data_cube(image, weight=weight, weight_cube_hdu=2)
            layers = [(im.weight, im.weight_layer) for im in group.images()]
            assert layers == [(2, 0), (2, 1), (2, 2)]
        else:
            with pytest.raises(ValueError, match='must match') as excinfo:
                config.load_fits_data_cube(image, weight=weight, weight_cube_hdu=2)
            message = str(excinfo.value)
            for detail in (image, weight, '(HDU 2)', str(expected), str(weight_dims)):
                assert detail in message
            assert not config.measurement_images

    def test_registers_all_derived_parameters_and_dependencies(self, config):
        """
        Only the first parameter of a list used to be registered with model
        fitting, so the catalog could not look up the others
        """
        dependencies = [ConstantParameter(2), ConstantParameter(3)]
        params = [DependentParameter(lambda value: value * 2, param) for param in dependencies]

        config.add_output_column('derived', params)

        assert config.model_fitting_parameter_columns == [('derived', params)]
        model_fitting = config.model_fitting
        assert set(model_fitting.dependent_parameter_dict) == {param.id for param in params}
        assert set(model_fitting.constant_parameter_dict) == {param.id for param in dependencies}

    def test_invalid_lists_leave_the_column_name_available(self, config):
        param = ConstantParameter(2)
        aperture = Aperture([5])

        with pytest.raises(ValueError):
            config.add_output_column('measurement', [])
        with pytest.raises(TypeError):
            config.add_output_column('measurement', [param, aperture])
        assert not config.model_fitting_parameter_columns
        assert not config.aperture_columns
        assert not config.model_fitting.constant_parameter_dict

        config.add_output_column('measurement', aperture)
        assert config.aperture_columns == [('measurement', [aperture])]

    def test_load_image_takes_a_measurement_image(self, config, asdf_metadata_file):
        """The point of the interface: the image already describes itself"""
        image = MeasurementImage(asdf_metadata_file, image='/data',
                                 gain_keyword='/meta/gain', fits_compat=False)
        group = config.load_image(image)

        assert list(group.images()) == [image]
        assert config.measurement_images[image.id] is image

    def test_load_image_builds_one_from_arguments(self, config, asdf_metadata_file):
        group = config.load_image(asdf_metadata_file, image='/data',
                                  gain_keyword='/meta/gain')
        image, = group.images()
        assert image.image == '/data'
        assert image.gain == 2.5

    def test_load_image_refuses_an_image_and_arguments_together(
            self, config, asdf_metadata_file):
        image = MeasurementImage(asdf_metadata_file, image='/data', gain=1.,
                                 fits_compat=False)
        with pytest.raises(TypeError, match='already describes its image'):
            config.load_image(image, gain=2.)

    def test_load_images_takes_images_that_differ(self, config, fits_multiple_hdu,
                                                  asdf_metadata_file):
        """Each carries its own selector, which a shared kwarg could not express"""
        images = [MeasurementImage(fits_multiple_hdu, image='IMAGE2', gain=1.,
                                   fits_compat=False),
                  MeasurementImage(asdf_metadata_file, image='/data', gain=2.,
                                   fits_compat=False)]
        group = config.load_images(images)

        assert [im.image for im in group.images()] == ['IMAGE2', '/data']
        assert [im.gain for im in group.images()] == [1., 2.]

    def test_load_image_does_not_use_the_fits_compat_metadata(self, config,
                                                              fits_with_primary):
        """A FITS file read through the new interface behaves like any other"""
        legacy, = config.load_fits_image(fits_with_primary).images()
        modern, = config.load_image(fits_with_primary).images()

        assert isinstance(legacy.meta, dict)
        assert legacy.meta['GAIN'] == '42'
        assert not isinstance(modern.meta, dict)
        assert modern.meta['GAIN'] == 42.0


class TestDataCubeSlices:
    def test_one_slice_per_layer(self, cube_asdf_file):
        slices = data_cube_slices(cube_asdf_file, image='/data', gain=1.)

        assert [s.image_layer for s in slices] == [0, 1, 2]
        assert all(s.image == '/data' and s.is_data_cube for s in slices)

    def test_serves_both_formats(self, cube_fits_file, cube_asdf_file):
        assert len(data_cube_slices(cube_fits_file, gain=1.)) == 3
        assert len(data_cube_slices(cube_asdf_file, image='/data', gain=1.)) == 3

    def test_a_weight_cube_is_matched_layer_by_layer(self, cube_asdf_file):
        slices = data_cube_slices(cube_asdf_file, weight_file=cube_asdf_file,
                                  image='/data', weight='/data',
                                  weight_type='weight', gain=1.)
        assert [s.weight_layer for s in slices] == [0, 1, 2]

    def test_a_two_dimensional_array_is_not_a_cube(self, asdf_metadata_file):
        with pytest.raises(ValueError, match='Not a data cube'):
            data_cube_slices(asdf_metadata_file, image='/data', gain=1.)
