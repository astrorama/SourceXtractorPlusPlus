"""
Test the image loader functions and `MeasurementConfig` class.
"""

import numpy as np
import pytest
from _SourceXtractorPy import Aperture
from astropy.io import fits

from sourcextractor.config.measurement_config import MeasurementConfig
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
            with pytest.raises(ValueError, match=f'contains {n_weights} image HDU') as excinfo:
                load(image, weight=weight)
            message = str(excinfo.value)
            assert weight in message
            assert image in message
            assert '3 measurement image' in message
            assert not config.measurement_images

        shared_weight = write_mef(tmp_path / 'shared_weight.fits', ones(4, 4))
        mef = write_mef(tmp_path / 'image.fits', *planes(3))
        group = MeasurementConfig().load_fits_image(mef, weight=shared_weight, weight_hdu=1)
        assert [im.weight_hdu for im in group.images()] == [1, 1, 1]

    @pytest.mark.parametrize('weight_dims', [(4, 5, 1), (4, 5, 4), (6, 5, 3), (4, 6, 3), (4, 5, 3)])
    def test_weight_cube_dimensions(self, config, tmp_path, weight_dims):
        expected = (4, 5, 3)
        image = write_mef(tmp_path / 'cube.fits', ones(*expected))
        weight = write_mef(tmp_path / 'weight.fits', ones(4, 5), ones(*weight_dims))

        if weight_dims == expected:
            group = config.load_fits_data_cube(image, weight=weight, weight_cube_hdu=2)
            layers = [(im.weight_hdu, im.weight_layer) for im in group.images()]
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

    def test_one_image(self, config, asdf_metadata_file):
        """An ASDF file yields exactly one image, named unless it is unambiguous"""
        group = config.load_asdf_image(asdf_metadata_file, image_name='/data',
                                       gain_keyword='/meta/gain')
        assert len(group) == 1
        image, = group.images()
        assert image.image_name == '/data'
        assert image.gain == 2.5

    def test_unambiguous_file_needs_no_name(self, asdf_metadata_file, config):
        """metadata.asdf holds a single candidate array"""
        group = config.load_asdf_image(asdf_metadata_file,
                                       gain_keyword='/meta/gain')
        assert len(group) == 1

    def test_ambiguous_file_is_refused(self, config, asdf_multiple_hdu):
        with pytest.raises(RuntimeError, match='nothing in the file says which one'):
            config.load_asdf_image(asdf_multiple_hdu, gain=1.)

    def test_registers_the_image(self, config, asdf_metadata_file):
        group = config.load_asdf_image(asdf_metadata_file, image_name='/data',
                                       gain=1.)
        image, = group.images()
        assert config.measurement_images[image.id] is image

    def test_one_image_per_file(self, config, asdf_metadata_file,
                                asdf_multiple_hdu):
        group = config.load_asdf_images([asdf_metadata_file, asdf_multiple_hdu],
                                        image_names=['/data', '/IMAGE'], gain=1.)
        assert len(group) == 2
        assert [im.image_name for im in group.images()] == ['/data', '/IMAGE']

    def test_singular_name_broadcasts(self, config, asdf_multiple_hdu):
        """One layout shared by every file is the common case"""
        group = config.load_asdf_images([asdf_multiple_hdu, asdf_multiple_hdu],
                                        image_name='/IMAGE2', gain=1.)
        assert [im.image_name for im in group.images()] == ['/IMAGE2', '/IMAGE2']

    def test_singular_and_plural_are_mutually_exclusive(self, config,
                                                        asdf_multiple_hdu):
        with pytest.raises(ValueError,
                           match='Pass either image_name or image_names'):
            config.load_asdf_images([asdf_multiple_hdu], image_name='/IMAGE',
                                    image_names=['/IMAGE'], gain=1.)

    def test_mismatched_plural_is_rejected(self, config, asdf_multiple_hdu):
        with pytest.raises(ValueError,
                           match='number of image files and image_names'):
            config.load_asdf_images([asdf_multiple_hdu, asdf_multiple_hdu],
                                    image_names=['/IMAGE'], gain=1.)

    def test_weight_names_follow_the_same_rule(self, config, asdf_multiple_hdu):
        group = config.load_asdf_images([asdf_multiple_hdu, asdf_multiple_hdu],
                                        image_name='/IMAGE',
                                        weight_names=['/IMAGE2', '/IMAGE'],
                                        gain=1.)
        assert [im.weight_name for im in group.images()] == ['/IMAGE2', '/IMAGE']

    def test_empty_list_is_rejected(self, config):
        with pytest.raises(ValueError, match='An empty list passed'):
            config.load_asdf_images([])


class TestMeasurementConfigLoadAsdfDataCube:
    """cube.asdf's /data is (depth 3, height 4, width 5)"""

    def test_one_image_per_layer(self, config, cube_asdf_file):
        group = config.load_asdf_data_cube(cube_asdf_file, image_name='/data',
                                           gain=1.)
        assert len(group) == 3
        assert [im.image_layer for im in group.images()] == [0, 1, 2]

    def test_every_slice_names_the_same_array(self, config, cube_asdf_file):
        group = config.load_asdf_data_cube(cube_asdf_file, image_name='/data',
                                           gain=1.)
        for im in group.images():
            assert im.image_name == '/data'
            assert im.is_data_cube

    def test_a_2d_array_is_not_a_cube(self, config, asdf_metadata_file):
        with pytest.raises(ValueError, match='Not a data cube'):
            config.load_asdf_data_cube(asdf_metadata_file, image_name='/data',
                                       gain=1.)

    def test_psf_list_must_match_the_layers(self, config, cube_asdf_file):
        with pytest.raises(ValueError, match='number of psf files'):
            config.load_asdf_data_cube(cube_asdf_file, psf=['a.psf', 'b.psf'],
                                       image_name='/data', gain=1.)

    def test_weight_list_must_match_the_layers(self, config, cube_asdf_file):
        with pytest.raises(ValueError, match='number of weight files'):
            config.load_asdf_data_cube(cube_asdf_file, weight=['a', 'b'],
                                       image_name='/data', gain=1.)

    def test_a_weight_cube_is_matched_layer_by_layer(self, config,
                                                     cube_asdf_file):
        group = config.load_asdf_data_cube(cube_asdf_file,
                                           weight=cube_asdf_file,
                                           image_name='/data',
                                           weight_name='/data',
                                           weight_type='weight', gain=1.)
        assert [im.weight_layer for im in group.images()] == [0, 1, 2]

    def test_a_flat_weight_image_is_shared(self, config, cube_asdf_file,
                                           asdf_metadata_file):
        """A two-dimensional weight array applies to every layer"""
        group = config.load_asdf_data_cube(cube_asdf_file,
                                           weight=asdf_metadata_file,
                                           image_name='/data',
                                           weight_name='/data',
                                           weight_type='weight', gain=1.)
        assert [im.weight_layer for im in group.images()] == [0, 0, 0]

    def test_a_mismatched_weight_cube_is_rejected(self, config, cube_asdf_file,
                                                  tmp_path):
        import asdf
        import numpy as np
        other = str(tmp_path / 'short_cube.asdf')
        asdf.AsdfFile({
            'data': np.zeros((2, 4, 5), dtype=np.float32)
        }).write_to(other)

        with pytest.raises(ValueError,
                           match='has 2 layers but the image cube has 3'):
            config.load_asdf_data_cube(cube_asdf_file, weight=other,
                                       image_name='/data', weight_name='/data',
                                       weight_type='weight', gain=1.)
