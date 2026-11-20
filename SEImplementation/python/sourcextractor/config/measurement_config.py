# -*- coding: utf-8 -*-

# Copyright © 2019-2022 Université de Genève, LMU Munich - Faculty of Physics, IAP-CNRS/Sorbonne Université
#
# This library is free software; you can redistribute it and/or modify it under
# the terms of the GNU Lesser General Public License as published by the Free
# Software Foundation; either version 3.0 of the License, or (at your option)
# any later version.
#
# This library is distributed in the hope that it will be useful, but WITHOUT
# ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
# FOR A PARTICULAR PURPOSE. See the GNU Lesser General Public License for more
# details.
#
# You should have received a copy of the GNU Lesser General Public License
# along with this library; if not, write to the Free Software Foundation, Inc.,
# 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA
from __future__ import annotations

import sys
from collections.abc import Iterable, Sequence
from itertools import repeat
from typing import Any, IO, TypeAlias, cast, overload

import _SourceXtractorPy as cpp

from ..dimensions import Dimensions
from .measurement_images import (DataCubeSlice, FitsFile, ImageGroup, MeasurementGroup,
                                 MeasurementImage)
from .model_fitting import FittableParameter, ModelFitting, ParameterBase


OutputColumn: TypeAlias = 'FittableParameter | cpp.Aperture | list[FittableParameter] | list[cpp.Aperture]'
# LATER: It may be possible to implement a special type just for leaf
# nodes, but in the meantime the is_leaf() requirement is a runtime check
Target: TypeAlias = MeasurementImage | MeasurementGroup | list[MeasurementImage] | list[MeasurementGroup]


class MeasurementConfig:
    """The measurement configuration manager"""

    def __init__(self) -> None:
        self._measurement_images: dict[int, MeasurementImage] = {}
        self._apertures_for_image: dict[int, cpp.Aperture] = {}
        self._used_names: set[str] = set()
        self._model_fitting_parameter_columns: list[tuple[str, FittableParameter]] = []
        self._aperture_columns: list[tuple[str, cpp.Aperture]] = []
        self._column_map: dict[type, list[tuple[str, Any]]] = {
            ParameterBase: self._model_fitting_parameter_columns,
            cpp.Aperture: self._aperture_columns
        }
        self._model_fitting = ModelFitting()

    @property
    def apertures_for_image(self) -> dict[int, cpp.Aperture]:
        return self._apertures_for_image

    @property
    def measurement_images(self) -> dict[int, MeasurementImage]:
        return self._measurement_images

    @property
    def model_fitting_parameter_columns(self) -> list[tuple[str, FittableParameter]]:
        return self._model_fitting_parameter_columns

    @property
    def aperture_columns(self) -> list[tuple[str, cpp.Aperture]]:
        return self._aperture_columns

    @property
    def model_fitting(self) -> ModelFitting:
        return self._model_fitting

    def add_measurement_image(self, image: MeasurementImage | MeasurementGroup) -> None:
        if isinstance(image, MeasurementImage):
            if image.id not in self._measurement_images:
                self._measurement_images[image.id] = image
        elif image.is_leaf():
            for member in image.images():
                self.add_measurement_image(member)
        else:
            for _, subgroup in image.subgroups():
                self.add_measurement_image(subgroup)

    # LATER: better typing for kwargs passed through to DataCubeSlice
    def load_fits_image(self, image: str, psf: str | list[str] | None = None,
                        weight: str | FitsFile | list[FitsFile] | list[str] | None = None,
                        **kwargs: Any) -> ImageGroup:
        """
        Creates an image group with the images of a (possibly multi-HDU) single FITS file.

        If image is multi-hdu, psf and weight can either be multi hdu or lists of individual files.

        In any case, they are matched in order and HDUs not containing images (two dimensional arrays) are ignored.
        A weight file must provide one image HDU per measurement image unless weight_hdu explicitly selects
        a weight HDU to reuse for every measurement image.

        :param image: The filename of the FITS file containing the image(s)
        :param psf: psf file or list of psf files
        :param weight: FITS file for the weight image or a list of such files

        :return: A ImageGroup representing the images
        """

        image_file = FitsFile(image)
        if "image_hdu" in kwargs.keys():
            image_hdu_list = [kwargs.pop("image_hdu")]
        else:
            image_hdu_list = image_file.hdu_list

        psf_file_list: Sequence[str | None]

        # handles the PSFs
        if isinstance(psf, list):
            if len(psf) != len(image_hdu_list):
                raise ValueError("The number of psf files must match the number of images!")
            psf_file_list = psf
            psf_hdu_list = [0] * len(psf_file_list)
        else:
            if "psf_hdu" in kwargs.keys():
                psf_hdu_list = [kwargs.pop("psf_hdu")] * len(image_hdu_list)
            else:
                # NOTE: Technically need not build a list here, but it is
                # normally a small list in practice
                psf_hdu_list = list(range(len(image_hdu_list)))
            psf_file_list = [psf] * len(image_hdu_list)

        weight_file_list: Sequence[str | FitsFile | None]

        # handles the weight maps
        if isinstance(weight, list):
            if len(weight) != len(image_hdu_list):
                raise ValueError("The number of weight files must match the number of images!")
            weight_file_list = weight
            weight_hdu_list = [0] * len(weight_file_list)
        elif weight is None:
            weight_file_list = [None] * len(image_hdu_list)
            weight_hdu_list = [0] * len(weight_file_list)
        else:
            if isinstance(weight, FitsFile):
                weight_filename = weight.filename
            else:
                weight_filename = weight
                weight = FitsFile(weight)

            if "weight_hdu" in kwargs.keys():
                weight_hdu_list = [kwargs.pop("weight_hdu")] * len(image_hdu_list)
            else:
                weight_hdu_list = weight.hdu_list
                if len(weight_hdu_list) != len(image_hdu_list):
                    raise ValueError(
                        f"Weight file {weight_filename!r} contains {len(weight_hdu_list)} image "
                        f"HDU(s), but {len(image_hdu_list)} measurement image(s) were selected "
                        f"from {image!r}. Provide one weight HDU per measurement image or set "
                        f"weight_hdu to reuse one."
                    )

            weight_file_list = [weight] * len(image_hdu_list)

        image_list = []
        it = zip(image_hdu_list, psf_file_list, psf_hdu_list, weight_file_list,
                 weight_hdu_list, strict=True)
        for hdu, psf_file, psf_hdu, weight_file, weight_hdu in it:
            image_list.append(MeasurementImage(image_file, psf_file, weight_file,
                                               image_hdu=hdu, psf_hdu=psf_hdu,
                                               weight_hdu=weight_hdu,
                                               **kwargs))
        for img in image_list:
            self._measurement_images[img.id] = img
        return ImageGroup(images=image_list)

    # LATER: better typing for kwargs passed through to DataCubeSlice
    def load_fits_images(self, images: str | list[str], psfs: list[str] | None = None,
                         weights: list[str] | None = None, **kwargs: Any) -> ImageGroup:
        """Creates an image group for the given images.

        Parameters
        ----------
        images : list of str
            A list of relative paths to the images FITS files. Can also be single string in which case,
            this function acts like load_fits_image
        psfs : list of str
            A list of relative paths to the PSF FITS files (optional). It must match the length of image_list or be None.
        weights : list of str
            A list of relative paths to the weight files (optional). It must match the length of image_list or be None.

        Returns
        -------
        ImageGroup
            A ImageGroup representing the images

        Raises
        ------
        ValueError
            In case of mismatched list of files
        """

        if isinstance(images, list):
            if len(images) == 0:
                raise ValueError("An empty list passed to load_fits_images")

            psf_list = _one_per_image(psfs, len(images), "psf")
            weight_list = _one_per_image(weights, len(images), "weight")

            groups = []
            for f, p, w in zip(images, psf_list, weight_list, strict=True):
                groups.append(self.load_fits_image(f, p, w, **kwargs))

            image_list: list[MeasurementImage] = []
            for g in groups:
                image_list += g.images()
            for img in image_list:
                self._measurement_images[img.id] = img
            return ImageGroup(images=image_list)
        else:
            return self.load_fits_image(images, psfs, weights, **kwargs)

    # LATER: better typing for kwargs passed through to MeasurementImage
    def load_asdf_image(self, image: str, psf: str | None = None,
                        weight: str | cpp.ImageFile | None = None, *,
                        image_name: str = '', weight_name: str = '',
                        wcs_name: str = '', **kwargs: Any) -> ImageGroup:
        """Creates an image group holding the one image of an ASDF file.

        Unlike a multi-extension FITS file, whose image HDUs are conventionally
        alternative frames of the same thing, an ASDF tree routinely bundles
        ancillary arrays beside the science one, e.g. error, weight, context,
        variance planes, and nothing in the file says which is the image.  So
        one image is loaded, and `image_name` has to say which unless the file
        holds exactly one candidate.

        Parameters
        ----------
        image : str
            The filename of the ASDF file containing the image
        psf : str
            A PSF file. ASDF PSFs are not supported, so this is a FITS image or
            a PSFEx model as for a FITS image.
        weight : str or ImageFile
            A file containing the pixel weights, of any supported format
        image_name : str
            Tree path of the ndarray to use as the image, e.g. ``/roman/data``
        weight_name : str
            Tree path of the ndarray to use as the weights
        wcs_name : str
            Tree path of the GWCS object to use

        Returns
        -------
        ImageGroup
            A group holding the single image

        See Also
        --------
        load_image : chooses a loader by the file's format
        """

        measurement_image = MeasurementImage(
            image, psf, weight, image_name=image_name,
            weight_name=weight_name, wcs_name=wcs_name, **kwargs)
        self._measurement_images[measurement_image.id] = measurement_image
        return ImageGroup(images=[measurement_image])

    # TODO: better typing for kwargs passed through to MeasurementImage
    def load_asdf_images(self, images: str | list[str],
                         psfs: list[str] | None = None,
                         weights: list[str] | None = None, *,
                         image_name: str = '', image_names: list[str] | None = None,
                         weight_name: str = '', weight_names: list[str] | None = None,
                         wcs_name: str = '', wcs_names: list[str] | None = None,
                         **kwargs: Any) -> ImageGroup:
        """Creates an image group for the given ASDF files, one image each.

        Each name selector comes in two forms: the singular applies to every
        file, which is what a set of files from one instrument normally wants,
        and the plural matches the files in order. They are mutually exclusive.

        Parameters
        ----------
        images : list of str
            The ASDF files, one image taken from each. Can also be a single
            string, in which case this acts like `load_asdf_image`.
        psfs : list of str
            PSF files, one per image, or None
        weights : list of str
            Weight files, one per image, or None
        image_name : str
            Tree path of the image ndarray, the same in every file
        image_names : list of str
            Tree path of the image ndarray in each file, in order
        weight_name, weight_names : str, list of str
            As above, for the weights
        wcs_name, wcs_names : str, list of str
            As above, for the coordinate system

        Returns
        -------
        ImageGroup
            A group holding one image per file

        Raises
        ------
        ValueError
            In case of mismatched lists, or if both forms of a selector
            were given

        See Also
        --------
        load_images : chooses a loader by the files' formats
        """

        # One code path: a single filename is just a list of one, so psfs and
        # weights are lists in every case
        if not isinstance(images, list):
            images = [images]

        if len(images) == 0:
            raise ValueError("An empty list passed to load_asdf_images")

        count = len(images)
        psf_list = _one_per_image(psfs, count, "psf")
        weight_list = _one_per_image(weights, count, "weight")
        image_name_list = _name_per_image(image_name, image_names, count, "image_name")
        weight_name_list = _name_per_image(weight_name, weight_names, count, "weight_name")
        wcs_name_list = _name_per_image(wcs_name, wcs_names, count, "wcs_name")

        image_list: list[MeasurementImage] = []
        it = zip(images, psf_list, weight_list, image_name_list, weight_name_list,
                 wcs_name_list, strict=True)
        for f, p, w, i_name, w_name, c_name in it:
            group = self.load_asdf_image(f, p, w, image_name=i_name,
                                         weight_name=w_name, wcs_name=c_name,
                                         **kwargs)
            image_list += group.images()

        for img in image_list:
            self._measurement_images[img.id] = img

        return ImageGroup(images=image_list)

    # LATER: better typing for kwargs passed through to DataCubeSlice
    def load_fits_data_cube(self, image: str, psf: str | list[str] | None = None,
                            weight: str | list[FitsFile] | None = None, image_cube_hdu: int = -1,
                            weight_cube_hdu: int = -1, **kwargs: Any) -> ImageGroup:
        """
        Creates an image group with the images of a data cube.

        weight can be a matching datacube, multi-hdu or list of individual images
        psf can be a multi-hdu or list of individual images to be matched

        In any case, they are matched in order and HDUs not containing images are ignored.
        A multi-extension weight file must provide one image HDU per measurement image.
        A weight cube must match the width, height, and depth of the measurement cube.

        :param image: The filename of the FITS file containing the image datacube
        :param psf: psf file or list of psf files
        :param weight: FITS file contianing a weight datacube, a MEF containing the weights
             or a list of such files
        :param image_cube_hdu: hdu containing the image datacube, default = first HDU containing image data
        :param weight_cube_hdu: hdu containing the weight datacube, default = first HDU containing image data

        :return: A ImageGroup representing the images
        """

        image_cube_file = FitsFile(image)

        if image_cube_hdu < 0:
            cube_hdu = image_cube_file.hdu_list[0]
        else:
            cube_hdu = image_cube_hdu

        dims = image_cube_file.get_dimensions(cube_hdu)

        if not dims.is_cube:
            raise ValueError("Not a data cube!")

        cube_size = dims.depth
        image_layers = range(cube_size)
        psf_hdus: Iterable[int]
        psf_files: Iterable[str] | Iterable[FitsFile] | Iterable[None]
        weight_hdus: Iterable[int]
        weight_layers: Iterable[int]
        weight_files: Iterable[FitsFile] | Iterable[None]

        # handles the PSFs
        if isinstance(psf, list):
            if len(psf) != cube_size:
                raise ValueError("The number of psf files must match the number of images!")
            psf_files = psf
            psf_hdus = repeat(0, cube_size)
        elif psf is None:
            psf_files = repeat(None, cube_size)
            psf_hdus = repeat(0, cube_size)
        else:
            psf_files = repeat(psf, cube_size)
            psf_hdus = range(cube_size)

        # handles the weight maps
        if isinstance(weight, list):
            if len(weight) != cube_size:
                raise ValueError("The number of weight files must match the number of images!")
            weight_files = weight
            weight_hdus = repeat(0, cube_size)
            weight_layers = repeat(0, cube_size)
        elif weight is None:
            weight_files = repeat(None, cube_size)
            weight_hdus = repeat(0, cube_size)
            weight_layers = repeat(0, cube_size)
        else:
            weight_fits_file = FitsFile(weight)
            weight_hdu_list = weight_fits_file.hdu_list
            if weight_cube_hdu < 0:
                weight_hdu = weight_hdu_list[0] if weight_hdu_list else None
            else:
                weight_hdu = weight_cube_hdu

            weight_dims = (weight_fits_file.get_dimensions(weight_hdu)
                           if weight_hdu is not None else Dimensions.empty())
            if weight_dims.is_cube:
                # handle weight as data cube
                if weight_dims.depth != cube_size:
                    raise ValueError(
                        f"Weight cube {weight!r} (HDU {weight_hdu}) has dimensions "
                        f"{tuple(weight_dims)}, but measurement cube {image!r} (HDU {cube_hdu}) "
                        f"has dimensions {tuple(dims)}. The width, height, and depth must match."
                    )
                # type assertion: at this point weight_hdu should not be None
                assert weight_hdu is not None
                weight_files = repeat(weight_fits_file, cube_size)
                weight_hdus = repeat(weight_hdu, cube_size)
                weight_layers = range(cube_size)
            else:
                # weight is a FITS without a datacube, assume MEF
                if len(weight_hdu_list) != cube_size:
                    raise ValueError(
                        f"Weight file {weight!r} contains {len(weight_hdu_list)} image HDU(s), "
                        f"but cube {image!r} provides {cube_size} measurement image(s). "
                        f"Provide one weight HDU per measurement image."
                    )
                weight_files = repeat(weight_fits_file, cube_size)
                weight_hdus = iter(weight_hdu_list)
                weight_layers = repeat(0, cube_size)

        image_list = []
        for psf_file, psf_hdu, weight_file, weight_hdu, image_layer, weight_layer in zip(
                psf_files, psf_hdus, weight_files, weight_hdus, image_layers, weight_layers):
            image_list.append(DataCubeSlice(image_cube_file, psf_file, weight_file,
                                            image_hdu=cube_hdu, psf_hdu=psf_hdu,
                                            weight_hdu=weight_hdu,
                                            image_layer=image_layer, weight_layer=weight_layer,
                                            **kwargs))

        for img in image_list:
            self._measurement_images[img.id] = img
        return ImageGroup(images=image_list)

    # TODO: better typing for kwargs passed through to DataCubeSlice
    def load_asdf_data_cube(self, image: str,
                            psf: str | list[str] | None = None,
                            weight: str | list[str] | None = None, *,
                            image_name: str = '', weight_name: str = '',
                            wcs_name: str = '', **kwargs: Any) -> ImageGroup:
        """Creates an image group with the layers of an ASDF data cube.

        Each layer becomes a `DataCubeSlice` measured separately.

        The weights may be a cube of their own, in which case it must have as
        many layers as the image and they are matched in order; a single
        two-dimensional array, which every layer then shares; or one file per
        layer.

        Parameters
        ----------
        image : str
            The filename of the ASDF file containing the image cube
        psf : str or list of str
            A PSF file, or one per layer. ASDF PSFs are not yet supported, so
            these are FITS images or PSFEx models.
        weight : str or list of str
            A file containing the weights, or one per layer
        image_name : str
            Tree path of the ndarray holding the cube, e.g. ``/roman/data``
        weight_name : str
            Tree path of the ndarray holding the weights
        wcs_name : str
            Tree path of the GWCS object to use

        Returns
        -------
        ImageGroup
            A group holding one image per layer

        Raises
        ------
        ValueError
            If the named array is not a data cube, or if a list or weight cube
            does not match its number of layers
        """

        image_file = cpp.ImageFile(image)
        dims = image_file.get_dimensions(image_name or 0)

        if not dims.is_cube:
            raise ValueError("Not a data cube!")

        cube_size = dims.depth
        psf_file_list: Iterable[str] | Iterable[None]
        psf_hdu_list: Iterable[int]
        weight_file_list: Iterable[str] | Iterable[None]
        weight_layer_list: Iterable[int]
        # TODO: A lot of the logic here is almost the same as the FITS version
        # of this function with a few exceptions; worth cleaning up later.

        # handles the PSFs, which stay FITS even for an ASDF image
        if isinstance(psf, list):
            if len(psf) != cube_size:
                raise ValueError("The number of psf files must match the "
                                 "number of images!")
            psf_file_list = psf
            psf_hdu_list = repeat(0, cube_size)
        elif psf is None:
            psf_file_list = repeat(None, cube_size)
            psf_hdu_list = repeat(0, cube_size)
        else:
            psf_file_list = repeat(psf, cube_size)
            psf_hdu_list = range(cube_size)

        # handles the weight maps
        if isinstance(weight, list):
            if len(weight) != cube_size:
                raise ValueError("The number of weight files must match the "
                                 "number of images!")
            weight_file_list = weight
            weight_layer_list = repeat(0, cube_size)
        elif weight is None:
            weight_file_list = repeat(None, cube_size)
            weight_layer_list = repeat(0, cube_size)
        else:
            weight_dims = cpp.ImageFile(weight).get_dimensions(weight_name or 0)
            weight_file_list = repeat(weight, cube_size)

            if weight_dims.is_cube:
                if weight_dims.depth != cube_size:
                    raise ValueError(
                        f"The weight map cube has {weight_dims.depth} layers "
                        f"but the image cube has {cube_size}")
                weight_layer_list = range(cube_size)
            else:
                # a plain two-dimensional array of weights, shared by
                # every layer
                weight_layer_list = repeat(0, cube_size)

        image_list = []
        it = zip(range(cube_size), psf_file_list, psf_hdu_list,
                 weight_file_list, weight_layer_list, strict=True)
        for image_layer, psf_file, psf_hdu, weight_file, weight_layer in it:
            image_list.append(DataCubeSlice(
                image_file, psf_file, weight_file,
                image_layer=image_layer, weight_layer=weight_layer,
                psf_hdu=psf_hdu, image_name=image_name,
                weight_name=weight_name, wcs_name=wcs_name, **kwargs))

        for img in image_list:
            self._measurement_images[img.id] = img

        return ImageGroup(images=image_list)

    def print_measurement_images(self, file: IO[str] | None = None) -> None:
        """
        Print a human-readable representation of the configured measurement images.

        Parameters
        ----------
        file : file object
            Where to print the representation. Defaults to `sys.stderr`
        """
        file = file or sys.stderr
        print('Measurement images:', file=file)
        for i in self._measurement_images:
            im = self._measurement_images[i]
            print(f'Image {i}', file=file)
            print(f'      File: {im.file}', file=file)
            print(f'       PSF: {im.psf_file}', file=file)
            print(f'    Weight: {im.weight_file}', file=file)

    def add_aperture_photometry(self, target: Target, apertures: float | list[float]) -> list[cpp.Aperture]:
        """
        Flux measurement from the image above the background inside a circular aperture.

        Parameters
        ----------
        target : MeasurementImage, MeasurementGroup, or list
            Target images on which to measure the aperture photometry. Leaf MeasurementGroup with a single image
            are accepted as a convenience, and may be a list of either.

        apertures : float or list of float
            Diameter of the aperture. As different MeasurementImage may not be aligned, nor have equivalent pixel size,
            the aperture is interpreted as diameter in pixels of a circle on the detection image.
            A transformation will be applied for each frame, so the covered area is equivalent.

        Returns
        -------
        list[Aperture]
            An `Aperture` object is an internal representation of a property on the measurement frame that contains the
            apertures. To actually get the measurements on the output catalog, you need to add explicitly them to the
            output.

        See Also
        --------
        add_output_column

        Notes
        -----
        This property will generate five columns with the prefix specified by `add_output_column`:
        - ``_flux`` and ``_flux_err``, for the flux and its associated error
        - ``_mag`` and ``_mag_err``, for the magnitude and its associated error
        - ``_flags``, to mark, for instance, saturation, boundary conditions, etc.

        For M apertures and N images, the cells on the output column will be an array of MxN fluxes.

        Examples
        --------
        >>> context = MeasurementConfig()
        >>> measurement_group = MeasurementGroup(load_fits_images(frames, psfs))
        >>> all_apertures = []
        >>> for img in measurement_group:
        >>>     all_apertures.extend(context.add_aperture_photometry(img, [5, 10, 20]))
        >>> context.add_output_column('aperture', all_apertures)
        """
        if isinstance(target, list):
            target_list = target
        else:
            target_list = cast(list[MeasurementImage] | list[MeasurementGroup], [target])

        if isinstance(apertures, list):
            apertures_list = apertures
        else:
            apertures = [apertures]

        apertures = [float(a) for a in apertures]
        outputs = []

        for t in target_list:
            if isinstance(t, MeasurementGroup):
                if not t.is_leaf():
                    raise Exception('The MeasurementGroup is not a leaf')
                elif len(t) != 1:
                    raise Exception(f'The MeasurementGroup contains {len(t)} images')
                img = next(iter(t))
            else:
                img = t

            if not isinstance(img, MeasurementImage):
                raise Exception(
                    f'Only MeasurementImage supported as targets, got {type(img)}')
            else:
                if img.id in self._apertures_for_image:
                    raise Exception(f'Apertures already set for the image {img.id}')
                self._apertures_for_image[img.id] = cpp.Aperture(apertures_list)
                outputs.append(self._apertures_for_image[img.id])

        return outputs

    def print_output_columns(self, file: IO[str] | None = None) -> None:
        """
        Print a human-readable representation of the configured output columns.

        Parameters
        ----------
        file : file object
            Where to print the representation. Defaults to `sys.stderr`
        """
        file = file or sys.stderr

        if self._model_fitting_parameter_columns:
            print('Model fitting parameter outputs:', file=file)
            for name, param_ids in self._model_fitting_parameter_columns:
                print(f'    {name} : {param_ids}', file=file)

        if self._aperture_columns:
            print('Aperture outputs:', file=file)
            for name, aper_ids in self._aperture_columns:
                print(f'    {name} : {aper_ids}', file=file)

    def add_output_column(self, name: str, params: OutputColumn) -> None:
        """
        Add a new set of columns to the output catalog.

        Parameters
        ----------
        name : str
            Name/prefix of the new set of columns
        params : ParameterBase, Aperture, or list
            A single property or a non-empty list of properties in the same category:
            ParameterBase for model fitting or Aperture for aperture photometry.

        Raises
        ------
        ValueError
            If the name has already been used or the list is empty
        TypeError
            If the properties do not all belong to one supported category

        See Also
        --------
        aperture.add_aperture_photometry
        model_fitting.ParameterBase
        """
        if name in self._used_names:
            raise ValueError(f'Column {name} is already set')

        if isinstance(params, list):
            params_list = params
        else:
            params_list = cast(list[FittableParameter] | list[cpp.Aperture], [params])

        del params  # use params_list instead

        if not params_list:
            raise ValueError(f'Output column {name} requires at least one parameter')

        for base, columns in self._column_map.items():
            if all(isinstance(param, base) for param in params_list):
                if base is ParameterBase:
                    for param in params_list:
                        self.model_fitting._register_parameter(cast(FittableParameter, param))
                columns.append((name, params_list))
                self._used_names.add(name)
                return

        raise TypeError(f'Output column {name} requires all model-fitting parameters or all apertures')


global_measurement_config = MeasurementConfig()
"""Single `MeasurementConfig` instance used by the global functions"""


def _name_per_image(name: str, names: list[str] | None, count: int,
                    what: str) -> list[str]:
    """
    Normalize a name selector given either once for all images or once each

    The singular form applies to every image, which is the common case when a
    set of files shares one internal layout; the plural form matches them in
    order. They are mutually exclusive.

    Parameters
    ----------
    name : str
        The singular form, e.g. the ``image_name`` argument.
    names : list of str, or None
        The plural form, e.g. the ``image_names`` argument.
    count : int
        How many images they have to match.
    what : str
        Named in the error messages, e.g. 'image_name'.

    Raises
    ------
    ValueError
        If both forms were given, or if the plural one does not match.
    """

    if names is None:
        return [name] * count

    if name:
        raise ValueError(f"Pass either {what} or {what}s, not both")

    if not isinstance(names, list) or len(names) != count:
        raise ValueError(f"The number of image files and {what}s must match!")

    return list(names)


@overload
def _one_per_image(files: None, count: int, what: str) -> list[None]: ...
@overload
def _one_per_image(files: list[str], count: int, what: str) -> list[str]: ...
def _one_per_image(files: list[str] | None, count: int, what: str) -> list[str] | list[None]:  # noqa: E302
    """
    Normalize an optional list of auxiliary files to one entry per image

    Parameters
    ----------
    files : list of str, or None
        The psfs or weights argument as the caller gave it.
    count : int
        How many images they have to match.
    what : str
        Named in the error message, e.g. 'psf'.

    Raises
    ------
    ValueError
        If a list was given and its length does not match.
    """

    if files is None:
        return [None] * count

    if not isinstance(files, list) or len(files) != count:
        raise ValueError(f"The number of image files and {what} files must match!")

    return list(files)
