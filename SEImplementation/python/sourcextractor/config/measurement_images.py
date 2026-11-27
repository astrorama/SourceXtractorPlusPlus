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

import os
import re
import sys
import warnings
from collections.abc import Iterator, Sequence
from typing import (TYPE_CHECKING, Any, Callable, ClassVar, IO, Literal, Self, TypeAlias,
                    overload)

import _SourceXtractorPy as cpp

from collections import defaultdict
from dataclasses import dataclass
from functools import cached_property
from io import StringIO

if TYPE_CHECKING:
    from sourcextractor.config.model_fitting import FittableModel
    from sourcextractor.dimensions import Dimensions


class FitsFile(cpp.FitsFile):
    def __init__(self, filename: str) -> None:
        super().__init__(filename)
        self.hdu_list = list(self.image_hdus)

    def __iter__(self) -> Iterator[int]:
        return iter(self.hdu_list)

    # NOTE: This deliberately overrides the base class's method of the same
    # name to allow returning a plain Python dict
    def get_headers(self, hdu: int) -> dict[str, str]:  # type: ignore[override]
        d = {}
        headers = super().get_headers(hdu)

        try:
            it = iter(headers)
            while it:
                a = next(it)
                d[a.key()] = headers[a.key()]
        except StopIteration:
            pass

        return d


class Metadata:
    """
    Read-only container for keyword-based image metadata lookup

    This abstracts file format differences regarding how metadata is stored.
    Currently supports checking that a value exists via ``in`` and keyword
    lookup via ``[]``, or `.get` which works similarly to `dict.get`.
    """

    # Implementation note: this wrapps the C++-level Metadata class but
    # allowing to slip in some additional synthetic metatdata at construction
    # time.  If the real metadata happens to have matching keys, the real
    # values take precence.
    def __init__(self, metadata: cpp.Metadata,
                 extra: dict[str, Any] | None = None) -> None:
        self._metadata = metadata
        self._extra = extra or {}

    def __contains__(self, key: str) -> bool:
        return key in self._metadata or key in self._extra

    def __getitem__(self, key: str) -> Any:
        if key in self._metadata:
            return self._metadata[key]

        return self._extra[key]  # else KeyError

    def get(self, key: str, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            return default


WeightType: TypeAlias = Literal['none', 'background', 'rms', 'variance', 'weight']


class CheckBoostProperties:
    """
    Mixin for Python subclasses of a Boost.Python class

    Rewrites every settable property inherited from the C++ base so that
    assignment is type-checked against the type of the attribute's current
    (or default) value.

    The numeric hierarchy is respected such that an existing float property
    allows an int to be assigned (and converted to float) but not vice-versa.
    """

    _checked: ClassVar[frozenset[str]] = frozenset()
    _boost_class: ClassVar[type] = type(cpp.Id)
    """
    Reference to the Boost.Python.class metaclass type

    It is not importable directly, so the only way to get a reference to it at
    runtime is from a known class implemented in Boost.Python.
    """

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        checked = set(cls._checked)
        for base in cls.__mro__[1:]:
            if not isinstance(base, cls._boost_class):
                continue
            for name, prop in vars(base).items():
                if isinstance(prop, property) and prop.fset and name not in checked:
                    checked.add(name)
                    setattr(cls, name, cls._checked_property(name, prop))

        cls._checked = frozenset(checked)

    @staticmethod
    def _checked_property(name: str, prop: property) -> property:
        fget: Callable[[Any], Any] = prop.fget  # type: ignore[assignment]
        fset: Callable[[Any, Any], None] = prop.fset  # type: ignore[assignment]

        def checked_fset(self: Any, value: Any) -> None:
            expected = type(fget(self))

            # Nothing to infer a type from, so nothing to check: an optional
            # property such as an image selector starts out as None
            if expected is type(None) or value is None:
                fset(self, value)
                return

            # bool is a subclass of int, so exclude it explicitly; an int,
            # however, is accepted where a float would be
            if (isinstance(value, bool) is not (expected is bool) or
                    not isinstance(value, (int, expected) if expected is float else expected)):
                raise TypeError(f'Expecting {expected.__name__} for {name}, '
                                f'got {type(value).__name__}')

            # At this point is only int or float
            if expected is float:
                value = float(value)

            fset(self, value)

        return property(fget, checked_fset, prop.fdel, prop.__doc__)


class MeasurementImage(cpp.MeasurementImage, CheckBoostProperties):
    """
    A MeasurementImage is the processing unit for SourceXtractor++. Measurements and model fitting can be done
    over one, or many, of them. It models the image, plus its associated weight file, PSF, etc.

    Parameters
    ----------
    image_file : str or FitsFile
        The path to a FITS file or ASDF file containing the image, or an instance of `FitsFile`
    psf_file : str
        The path to a PSF. It can be either a FITS image, or a PSFEx model.
    weight_file : str or FitsFile
        The path to a FITS image with the pixel weights, or an instance of `FitsFile`
    gain : float
        Image gain. If None, `gain_keyword` will be used instead.
    gain_keyword : str
        Keyword for the header containing the gain.
    saturation : float
        Saturation value. If None, `saturation_keyword` will be used instead.
    saturation_keyword : str
        Keyword for the header containing the saturation value.
    flux_scale : float
        Flux scaling. Each pixel value will be multiplied by this. If None, `flux_scale_keyword` will be used
        instead.
    flux_scale_keyword : str
        Keyword for the header containing the flux scaling.
    weight_type : str
        The type of the weight image. It must be one of:

            - none
                The image itself is used to compute internally a constant variance (default)
            - background
                The image itself is used to compute internally a variance map
            - rms
                The weight image must contain a weight-map in units of absolute standard deviations
                (in ADUs per pixel).
            - variance
                The weight image must contain a weight-map in units of relative variance.
            - weight
                The weight image must contain a weight-map in units of relative weights. The data are converted
                to variance units.
    weight_absolute : bool
        If False, the weight map will be scaled according to an absolute variance map built from the image itself.
    weight_scaling : float
        Apply an scaling to the weight map.
    weight_threshold : float
        Pixels with weights beyond this value are treated just like pixels discarded by the masking process.
    constant_background : float
        If set a constant background of that value is assumed for the image instead of using automatic detection
    image : int or str, optional
        Which image within the file: an index, or a name, which is whatever the format calls one --
        an ASDF tree path such as ``/roman/data``, or a FITS ``EXTNAME``. If unspecified this means
        file's only image, or the first of several, if this is unambiguous. An ASDF file holding more
        than one array that could be an image must be named, for example.  But not in the case of a
        FITS file containing only one image extension.
    weight : int or str, optional
        As `image`, for the weight file.
    wcs : str, optional
        Which coordinate system to use, for a format that may hold several with no fixed
        association to the image arrays. That is the case for ASDF; ignored for FITS.
    psf_hdu : int
        For a multi-extension PSFx FITS file, which HDU to read.
    psf_renormalize : bool
        If True, the PSF will be renormalized to have a total flux of 1.0. Default True
    fits_compat : bool
        Keep the FITS-specific behaviour that predates the format-agnostic interface, which today
        means what `meta` is for a FITS file: a dict of stringified headers plus three synthetic
        filename entries, rather than the `Metadata` object every other format gives. Default
        True, so existing configurations are unaffected; the `load_image` family turns it off, so
        a FITS file read through the new interface behaves like any other.
    image_hdu : int, optional
        The older spelling of an `image` index. Keyword-only, and mutually exclusive with `image`.
    weight_hdu : int, optional
        The older spelling of a `weight` index. Keyword-only, and mutually exclusive with `weight`.

    Notes
    -----
    `gain` defaults to 0 when neither it nor `gain_keyword` yields a value, which is warned about
    because it leaves the photometric errors wrong. The `saturation` and `flux_scale` defaults mean
    "no saturation limit" and "no scaling", so they are taken silently.

    .. versionchanged:: 1.2.0
        The first parameter was renamed from ``fits_file`` to `image_file`, since it now accepts
        other formats. ``fits_file`` still works as a keyword argument, with a
        `DeprecationWarning`, and rejects anything that is not FITS.

    .. versionchanged:: 1.2.0
        Falling back to a `gain` of 0 now warns. It was previously silent.

    .. versionchanged:: 1.2.0
        `meta` is built on first use rather than in the constructor, and for a format other than
        FITS it is the `Metadata` object itself, whose keys are the format's own and whose values
        keep their types, rather than a dict of stringified FITS headers.

    .. versionchanged:: 1.2.0
        `image` and `weight` take an index or a name, replacing ``image_hdu`` and ``weight_hdu``,
        which remain as keyword-only spellings of an index, and as properties that read as
        the index, or None when the selector is a name or unset.

    .. versionadded:: 1.2.0
        `fits_compat`, which the `load_image` family sets to False.
    """

    def __init__(self, image_file: str | cpp.ImageFile | None = None,
                 psf_file: str | None = None,
                 weight_file: str | cpp.ImageFile | None = None,
                 gain: float | None = None, gain_keyword: str = 'GAIN',
                 saturation: float | None = None, saturation_keyword: str = 'SATURATE',
                 flux_scale: float | None = None, flux_scale_keyword: str = 'FLXSCALE',
                 weight_type: WeightType = 'none', weight_absolute: bool = False,
                 weight_scaling: float = 1., weight_threshold: float | None = None,
                 constant_background: float | None = None,
                 image: ImageSelector = None, weight: ImageSelector = None,
                 wcs: str = '', psf_hdu: int | None = None,
                 psf_renormalize: bool = True, fits_compat: bool = True,
                 *,
                 image_hdu: int | None = None, weight_hdu: int | None = None,
                 fits_file: str | cpp.ImageFile | None = None) -> None:
        """
        Constructor.
        """
        if fits_file is not None:
            if image_file is not None:
                raise TypeError('pass the image as image_file; fits_file is a '
                                'deprecated alias for it')
            warnings.warn('the fits_file argument is deprecated; use image_file',
                          DeprecationWarning, stacklevel=2)
            image_file = fits_file

        if image_file is None:
            raise TypeError('MeasurementImage requires an image file')

        file_path = _filename_of(image_file)
        self._image_format = cpp.ImageFile(file_path).format
        self._fits_compat = fits_compat

        if fits_file is not None and self._image_format != 'fits':
            raise ValueError(f'{file_path} is not a FITS file; the deprecated '
                             f'fits_file argument accepts only FITS')

        super().__init__(os.path.abspath(file_path),
                         os.path.abspath(psf_file) if psf_file else '',
                         os.path.abspath(_filename_of(weight_file)) if weight_file else '')

        # image_hdu and weight_hdu are the older spelling of an index selector
        image = _one_selector(image, image_hdu, 'image')
        weight = _one_selector(weight, weight_hdu, 'weight')

        if psf_hdu is not None and psf_hdu < 0:
            raise ValueError('HDU indices start at 0')

        self.image = self._checked_selector(image, 'image')
        self.weight = self._checked_selector(weight, 'weight')
        self.wcs = wcs

        self.gain = self._from_keyword(gain, gain_keyword, 0., 'gain')
        self.saturation = self._from_keyword(saturation, saturation_keyword, 0.)
        self.flux_scale = self._from_keyword(flux_scale, flux_scale_keyword, 1.)
        self.weight_type = weight_type
        self.weight_absolute = weight_absolute
        self.weight_scaling = weight_scaling
        if weight_threshold is None:
            self.has_weight_threshold = False
        else:
            self.has_weight_threshold = True
            self.weight_threshold = weight_threshold

        if constant_background is not None:
            self.is_background_constant = True
            self.constant_background_value = constant_background
        else:
            self.is_background_constant = False
            self.constant_background_value = -1

        if psf_hdu is not None:
            self.psf_hdu = psf_hdu
        elif isinstance(self.image, int):
            # Historically psf_hdu defaulted to image_hdu
            self.psf_hdu = self.image
        else:
            self.psf_hdu = 0

        self.psf_renormalize = psf_renormalize

    @cached_property
    def meta(self) -> dict[str, str] | Metadata:
        """
        Metadata of the selected image, read from the file on first use

        For FITS this is a dict of the stringified headers plus three synthetic
        filename entries.  For every other file format it is the `Metadata`
        object which wraps the file format-specific metadata.

        .. note::

            The asymmetry of this property is historical: previously metadata
            from FITS keywords were all converted to strings and returned as
            a dict.  This decision is debateable in how it loses type
            information, from the original FITS keywords, but is kept for
            backwards compatibility.
        """
        # The synthetic metadata added for every image (for use with grouping
        # ByKeyword)
        extra: dict[str, str] = {
            'IMAGE_FILENAME': self.file,
            'PSF_FILENAME': self.psf_file,
            'WEIGHT_FILENAME': self.weight_file
        }

        # FITS-specific parts for backwards-compatibility; fill the rest of the
        # meta dict with keywords read from the selected FITS HDU, values
        # converted to strings.
        if self._image_format == 'fits' and self._fits_compat:
            fits_file = FitsFile(self.file)
            hdu_idx = _fits_hdu_of(fits_file, self.image)
            extra.update(fits_file.get_headers(hdu_idx))
            return extra

        meta = cpp.ImageFile(self.file).get_metadata(self.image)
        return Metadata(meta, extra)

    @property
    def image_hdu(self) -> int | None:
        """
        For backwards-compatibility, on FITS images only

        This is largely replaced by the `.image` `ImageSelector`.
        """

        if self._image_format != 'fits':
            return None

        return self.image if isinstance(self.image, int) else None

    @property
    def weight_hdu(self) -> int | None:
        """
        For backwards-compatibility, on FITS images only

        This is largely replaced by the `.weight` `ImageSelector`.
        """

        if self._image_format != 'fits':
            return None

        return self.weight if isinstance(self.weight, int) else None

    def __str__(self) -> str:
        """
        Returns
        -------
        str
            Human readable representation for the object
        """
        return (f'Image {self.id}: {self.file} / {self.image}, '
                f'PSF: {self.psf_file} / {self.psf_hdu}, '
                f'Weight: {self.weight_file} / {self.weight}')

    @staticmethod
    def _checked_selector(selector: ImageSelector, what: str) -> ImageSelector:
        """Reject a selector that is neither an index, a name, nor None"""

        if selector is None or isinstance(selector, str):
            return selector

        if isinstance(selector, bool) or not isinstance(selector, int):
            raise TypeError(f'{what} must be an int, a str, or None, not '
                            f'{type(selector).__name__}')

        if selector < 0:
            raise ValueError(f'{what} index starts at 0')

        return selector

    def _from_keyword(self, given: float | None, keyword: str, default: float,
                      warn_missing: str | None = None) -> float:
        """
        Use the given value; failing that look it up in the metadata under
        keyword; failing that fall back on default, warning first if
        warn_missing names what was missing
        """

        if given is not None:
            return given

        if keyword not in self.meta:
            if warn_missing:
                warnings.warn(f'no {warn_missing} given for {self.file}, and '
                              f'its metadata has no {keyword!r}; falling back '
                              f'to {default}', stacklevel=3)

            return default

        return float(self.meta[keyword])


class DataCubeSlice(MeasurementImage):
    """
    One layer of a data cube, measured as an image of its own

    Takes everything `MeasurementImage` takes, plus which layer of the image
    and of the weight cube to use.

    Parameters
    ----------
    image_layer : int
        Index of the layer of the image cube
    weight_layer : int
        Index of the layer of the weight cube, if the weights are a cube too
    """

    def __init__(self, image_file: str | cpp.ImageFile | None = None,
                 psf_file: str | None = None,
                 weight_file: str | cpp.ImageFile | None = None,
                 gain: float | None = None, gain_keyword: str = 'GAIN',
                 saturation: float | None = None, saturation_keyword: str = 'SATURATE',
                 flux_scale: float | None = None, flux_scale_keyword: str = 'FLXSCALE',
                 weight_type: WeightType = 'none', weight_absolute: bool = False,
                 weight_scaling: float = 1., weight_threshold: float | None = None,
                 constant_background: float | None = None,
                 image: ImageSelector = None, weight: ImageSelector = None,
                 wcs: str = '', psf_hdu: int | None = None,
                 psf_renormalize: bool = True, fits_compat: bool = True,
                 image_layer: int = 0, weight_layer: int = 0,
                 image_hdu: int | None = None, weight_hdu: int | None = None,
                 *,
                 fits_file: str | cpp.ImageFile | None = None) -> None:
        super().__init__(
            image_file=image_file, psf_file=psf_file, weight_file=weight_file,
            gain=gain, gain_keyword=gain_keyword,
            saturation=saturation, saturation_keyword=saturation_keyword,
            flux_scale=flux_scale, flux_scale_keyword=flux_scale_keyword,
            weight_type=weight_type, weight_absolute=weight_absolute,
            weight_scaling=weight_scaling, weight_threshold=weight_threshold,
            constant_background=constant_background,
            image=image, weight=weight, wcs=wcs, psf_hdu=psf_hdu,
            psf_renormalize=psf_renormalize, fits_compat=fits_compat,
            image_hdu=image_hdu, weight_hdu=weight_hdu,
            fits_file=fits_file
        )

        self.is_data_cube = True
        self.image_layer = image_layer
        self.weight_layer = weight_layer

    def __str__(self) -> str:
        """
        Returns
        -------
        str
            Human readable representation for the object
        """
        image = self.image
        weight = self.weight
        return (f'DataCubeSlice {self.id}: {self.file} / {image} / {self.image_layer}, '
                f'PSF: {self.psf_file} / {self.psf_hdu}, '
                f'Weight: {self.weight_file} / {weight} / {self.weight_layer}')


@dataclass(frozen=True)
class ImageSource:
    """
    One image within a file: the file, and the selector that picks the image

    The Python-side counterpart of the C++ ``ImageSource``, for the questions
    the configuration asks about an image before anything reads its pixels.
    """

    file: cpp.ImageFile
    selector: ImageSelector = None

    @classmethod
    def cube(cls, file: cpp.ImageFile | str, selector: ImageSelector = None) -> Self:
        """
        The selected image, which has to be a data cube

        Raises
        ------
        ValueError
            If the selected image is not three-dimensional.
        """

        image_file = file if isinstance(file, cpp.ImageFile) else cpp.ImageFile(file)
        cube = cls(image_file, selector)

        if not cube.is_cube:
            raise ValueError('Not a data cube!')

        return cube

    @cached_property
    def dims(self) -> Dimensions:
        # The base class's method, since FitsFile overrides it with its own
        # axis order
        return cpp.ImageFile.get_dimensions(self.file, self.selector)

    @property
    def is_cube(self) -> bool:
        return self.dims.is_cube

    def __str__(self) -> str:
        path = repr(self.file.filename)

        if self.selector is None:
            return path

        if isinstance(self.selector, int) and self.file.format == 'fits':
            return f'{path} (HDU {self.selector})'

        return f'{path} (image {self.selector!r})'


MeasuredImages: TypeAlias = 'ImageSource | Sequence[ImageSource]'
"""
What auxiliary images are matched to: the layers of one data cube, or a
sequence of images
"""


AuxFile: TypeAlias = str | cpp.ImageFile
"""A file holding auxiliary images, as a path or as an already-opened file"""


@dataclass(frozen=True)
class ImageAux:
    """
    One auxiliary image used alongside a measurement image

    Measurement images are accompanied by other images describing them: their
    weights, their PSFs. Each of those names a file and which image within that
    file to use, and each kind has its own rule for spreading a single argument
    over several measurement images, which `broadcast` applies.

    :meta private:
    """

    file: AuxFile | None = None
    selector: ImageSelector = None

    noun: ClassVar[str] = 'auxiliary'
    """How this kind of auxiliary image is named in error messages"""

    @classmethod
    def broadcast(cls, source: AuxFile | Sequence[AuxFile] | None,
                  over: MeasuredImages,
                  selector: ImageSelector = None) -> list[Self]:
        """
        One of these per measurement image, matched in order

        Parameters
        ----------
        source : str, ImageFile, a sequence of either, or None
            The argument as the caller gave it: a sequence, which goes to
            `one_per_image`, or a single file, which `spread` divides among
            them
        over : ImageSource or sequence of ImageSource
            The measurement images: a data cube, meaning its layers, or a
            sequence of images
        selector : int, str, or None
            Which image within the file, if the caller selected one

        Returns
        -------
        list
            One per measurement image, in order

        Raises
        ------
        ValueError
            If a sequence of files does not hold one per measurement image.
        """

        if source is None or not isinstance(source, (str, cpp.ImageFile)):
            count, _ = cls._count_and_name(over)
            return cls.one_per_image(source, count, selector)

        return cls.spread(source, over, selector)

    @classmethod
    def one_per_image(cls, sources: Sequence[AuxFile] | None, count: int,
                      selector: ImageSelector = None) -> list[Self]:
        """
        One file per measurement image, taken in order

        Unlike `broadcast` this never divides a single file among several
        measurement images, which is what a caller wants when the images come
        from separate files that are themselves broadcast over.

        Raises
        ------
        ValueError
            If the sequence does not hold one file per measurement image.
        """

        if sources is None:
            return [cls()] * count

        files = list(sources)

        if len(files) != count:
            raise ValueError(f'The number of {cls.noun} files must match '
                             f'the number of images!')

        return [cls(one, selector) for one in files]

    @classmethod
    def spread(cls, file: AuxFile, over: MeasuredImages,
               selector: ImageSelector = None) -> list[Self]:
        """
        Divide the images of one file among the measurement images

        What a single file holds is particular to each kind of auxiliary image,
        so subclasses implement this.
        """

        raise NotImplementedError

    @staticmethod
    def _count_and_name(over: MeasuredImages) -> tuple[int, str]:
        """How many measurement images there are, and how to name them in an error"""

        if isinstance(over, ImageSource):
            count = over.dims.depth if over.is_cube else 1
            return count, f'{count} measurement image(s), the layers of cube {over}'

        files = ', '.join(dict.fromkeys(repr(one.file.filename) for one in over))
        return len(over), f'{len(over)} measurement image(s) from {files}'


@dataclass(frozen=True)
class Weight(ImageAux):
    """
    The weights of one measurement image

    Parameters
    ----------
    layer : int
        Which layer of the weights, if they are a data cube

    :meta private:
    """

    layer: int = 0

    noun: ClassVar[str] = 'weight'

    @classmethod
    def spread(cls, file: AuxFile, over: MeasuredImages,
               selector: ImageSelector = None) -> list[Self]:
        """
        A weight file is itself a sequence of images, matched in order

        It may hold a cube matching a measurement cube, or as many separate
        images as there are measurement images. A single two-dimensional image
        is shared by every measurement image only when selected explicitly by
        name or index.
        """

        count, measured = cls._count_and_name(over)
        opened = cpp.ImageFile(_filename_of(file))
        selectors = ([selector] if selector is not None
                     else _image_selectors(opened))

        if len(selectors) == 1:
            weights = ImageSource(opened, selectors[0])

            if weights.is_cube:
                if isinstance(over, ImageSource):
                    if weights.dims != over.dims:
                        raise ValueError(
                            f'The {cls.noun} cube {weights} has dimensions '
                            f'{tuple(weights.dims.with_axis_order("xy"))}, but measurement cube '
                            f'{over} has dimensions {tuple(over.dims.with_axis_order("xy"))}; '
                            f'the width, height, and '
                            f'depth must match')
                elif weights.dims.depth != count:
                    raise ValueError(
                        f'The {cls.noun} cube {weights} has {weights.dims.depth} layers, '
                        f'but there are {measured}; they must match')

                return [cls(file, weights.selector, layer) for layer in range(count)]

            # Only a selected image is shared; an unselected one is matched
            # one-to-one like any other, below
            if selector is not None:
                return [cls(file, weights.selector)] * count

        if len(selectors) != count:
            raise ValueError(
                f'The {cls.noun} file {opened.filename!r} contains {len(selectors)} '
                f'image(s), but there are {measured}; provide one {cls.noun} image '
                f'per measurement image, or select one to share')

        return [cls(file, one) for one in selectors]


@dataclass(frozen=True)
class Psf(ImageAux):
    """
    The PSF of one measurement image

    :meta private:
    """

    noun: ClassVar[str] = 'psf'

    @property
    def path(self) -> str | None:
        """Where the PSF is, as the path that `MeasurementImage` wants"""

        return None if self.file is None else _filename_of(self.file)

    @property
    def hdu(self) -> int:
        """Which HDU of the PSF file to read; a PSF is selected by index"""

        return self.selector if isinstance(self.selector, int) else 0

    @classmethod
    def spread(cls, file: AuxFile, over: MeasuredImages,
               selector: ImageSelector = None) -> list[Self]:
        """
        One PSF file holds one PSF per HDU, in order

        A PSFEx file is a table so unlike a weight file its contents cannot
        be enumerated to check that count.
        """

        count, _ = cls._count_and_name(over)

        if selector is not None:
            return [cls(file, selector)] * count

        return [cls(file, hdu) for hdu in range(count)]


def _image_selectors(image_file: cpp.ImageFile) -> list[ImageSelector]:
    """
    One selector per image in a file, in file order

    Prefers the names, which is all an ASDF file has. FITS extensions need not
    be named, and an unnamed one can only be selected by its HDU number.
    """

    names = image_file.image_names

    if names and all(names):
        return list(names)

    return list(cpp.FitsFile(image_file.filename).image_hdus)


GroupingMethod: TypeAlias = Callable[
    [list[MeasurementImage]],
    list[tuple[str, list[MeasurementImage]]]
]


class ImageGroup:
    """
    Models the grouping of images. Measurement can *not* be made directly on instances of this type.
    The configuration must be "frozen" before creating a MeasurementGroup

    See Also
    --------
    MeasurementGroup
    """

    # NOTE: It would be clearer if ImageGroup (and correspondingly
    # MeasurementGroup) were either split into leaf/non-leaf classes or had
    # more unified semantics.  This bites in particular when iterating over an
    # ImageGroup which has different semantics in the leaf/non-leaf cases.  I
    # added the separate .images() and .subgroups() iterators that better
    # capture the sematic differences.

    @overload
    def __init__(self, *, images: Sequence[MeasurementImage]) -> None: ...
    @overload
    def __init__(self, *, subgroups: Sequence[tuple[str, ImageGroup]]) -> None: ...
    def __init__(self, **kwargs: Any) -> None:  # noqa: E301
        """
        Constructor. It is not recommended to be used directly. Use instead load_fits_image or load_fits_images.
        """
        self.__images = []
        self.__subgroups: list[tuple[str, ImageGroup]] | None = None
        self.__subgroup_names = set()
        if len(kwargs) != 1 or ('images' not in kwargs and 'subgroups' not in kwargs):
            raise ValueError('ImageGroup only takes as parameter one of "images" or "subgroups"')
        key = list(kwargs.keys())[0]
        if key == 'images':
            if isinstance(kwargs[key], list):
                self.__images = list(kwargs[key])
            else:
                self.__images = [kwargs[key]]
        if key == 'subgroups':
            self.__subgroups = list(kwargs[key])
            for name, _ in self.__subgroups:
                self.__subgroup_names.add(name)

    def __len__(self) -> int:
        """
        See Also
        --------
        is_leaf

        Returns
        -------
        int
            How may subgroups or images are there in this group
        """
        if self.__subgroups:
            return len(self.__subgroups)
        else:
            return len(self.__images)

    def __iter__(self) -> Iterator[tuple[str, ImageGroup]] | Iterator[MeasurementImage]:
        """
        Allows to iterate on the contained subgroups or images

        See Also
        --------
        is_leaf

        Returns
        -------
        iterator
        """
        if self.__subgroups:
            return self.subgroups()
        else:
            return self.images()

    def images(self) -> Iterator[MeasurementImage]:
        """
        Allows to iterate on the contained images

        If ``not self.is_leaf`` this returns an empty iteration.

        See Also
        --------
        is_leaf

        Returns
        -------
        iterator
        """
        return iter(self.__images)

    def subgroups(self) -> Iterator[tuple[str, ImageGroup]]:
        """
        Allows to iterate on the contained subgroups, if any

        If ``self.is_leaf`` this returns an empty iteration.

        See Also
        --------
        is_leaf

        Returns
        -------
        iterator
        """
        return iter(self.__subgroups or [])

    def split(self, grouping_method: GroupingMethod) -> None:
        """
        Splits the group in various subgroups, applying a filter on the contained images. If the group has
        already been split, applies the split to each subgroup.

        Parameters
        ----------
        grouping_method : callable
            A callable that receives as a parameter the list of contained images, and returns
            a list of tuples, with the grouping key value, and the list of grouped images belonging to the given key.

        See Also
        --------
        ByKeyword
        ByPattern

        Raises
        -------
        ValueError
            If some images have not been grouped by the callable.
        """
        if self.__subgroups:
            # if we are already subgrouped, apply the split to the subgroups
            for _, sub_group in self.__subgroups:
                sub_group.split(grouping_method)
        else:
            subgrouped_images = grouping_method(self.__images)
            if sum(len(p[1]) for p in subgrouped_images) != len(self.__images):
                self.__subgroups = None
                raise ValueError('Some images were not grouped')
            self.__subgroups = []
            for k, im_list in subgrouped_images:
                assert k not in self.__subgroup_names
                self.__subgroup_names.add(k)
                self.__subgroups.append((k, ImageGroup(images=im_list)))
            self.__images = []

    def add_images(self, images: MeasurementImage | list[MeasurementImage]) -> None:
        """
        Add new images to the group.

        Parameters
        ----------
        images : list of, or a single, MeasurementImage

        Raises
        ------
        ValueError
            If the group has been split, no new images can be added.
        """
        if self.__subgroups is not None:
            raise ValueError('ImageGroup is already subgrouped')
        if isinstance(images, MeasurementImage):
            self.__images.append(images)
        else:
            self.__images.extend(images)

    def add_subgroup(self, name: str, group: ImageGroup) -> None:
        """
        Add a subgroup to a group.

        Parameters
        ----------
        name : str
            The new of the new group

        group : ImageGroup
        """
        if self.__subgroups is None:
            raise Exception('ImageGroup is not subgrouped yet')
        if name in self.__subgroup_names:
            raise Exception(f'Subgroup {name} alread exists')
        self.__subgroup_names.add(name)
        self.__subgroups.append((name, group))

    def is_leaf(self) -> bool:
        """
        Returns
        -------
        bool
            True if the group is a leaf group
        """
        return self.__subgroups is None

    def __getitem__(self, name: str) -> ImageGroup:
        """
        Get a subgroup.

        Parameters
        ----------
        name : str
            The name of the subgroup.

        Returns
        -------
        ImageGroup
            The matching group.

        Raises
        ------
        ValueError
            If the group has not been split.
        KeyError
            If the group has not been found.
        """
        if self.__subgroups is None:
            raise ValueError('ImageGroup is not subgrouped yet')
        try:
            return next(x for x in self.__subgroups if x[0] == name)[1]
        except StopIteration:
            raise KeyError(f'Group {name} not found')

    def print(self, prefix: str = '', show_images: bool = False,
              file: IO[str] | None = None) -> None:
        """
        Print a human-readable representation of the group.

        Parameters
        ----------
        prefix : str
            Print each line with this prefix. Used internally for indentation.
        show_images : bool
            Show the images belonging to a leaf group.
        file : file object
            Where to print the representation. Defaults to sys.stderr
        """
        file = file or sys.stderr
        if self.__subgroups is None:
            print(f'{prefix}Image List ({len(self.__images)})', file=file)
            if show_images:
                for im in self.__images:
                    print(f'{prefix}  {im}', file=file)
        else:
            sub = ','.join(str(x) for x, _ in self.__subgroups)
            print(f'{prefix}Image sub-groups: {sub}', file=file)
            for name, group in self.__subgroups:
                print(f'{prefix}  {name}:', file=file)
                group.print(prefix + '    ', show_images, file)

    def __str__(self) -> str:
        """
        Returns
        -------
        str
            A human-readable representation of the group
        """
        string = StringIO()
        self.print(show_images=True, file=string)
        return string.getvalue()


class ByKeyword:
    """
    Callable that can be used to split an ImageGroup by a keyword value (i.e. FILTER).

    Parameters
    ----------
    key : str
        FITS header keyword (i.e. FILTER)

    See Also
    --------
    ImageGroup.split
    """

    def __init__(self, key: str) -> None:
        """
        Constructor.
        """
        self.__key = key

    def __call__(self, images: list[MeasurementImage]) -> list[tuple[str, list[MeasurementImage]]]:
        """
        Parameters
        ----------
        images : list of MeasurementImage
            List of images to group

        Returns
        -------
        list of tuples of str and list of MeasurementImage
            i.e. [
                (R, [frame_r_01.fits,  frame_r_02.fits]),
                (G, [frame_g_01.fits,  frame_g_02.fits])
            ]
        """
        result: defaultdict[str, list[MeasurementImage]] = defaultdict(list)
        for im in images:
            if self.__key not in im.meta:
                raise KeyError(f'The image {im.file}[{im.image}] does not contain the key {self.__key}')

            # Ensure group names are strings
            result[str(im.meta[self.__key])].append(im)
        return [(k, result[k]) for k in result]


class ByPattern:
    """
    Callable that can be used to split an ImageGroup by a keyword value (i.e. FILTER), applying a regular
    expression and using the first matching group as key.

    Parameters
    ----------
    key : str
        FITS header keyword
    pattern : str
        Regular expression. The first matching group will be used as grouping key.

    See Also
    --------
    ImageGroup.split
    """

    def __init__(self, key: str, pattern: str) -> None:
        """
        Constructor.
        """
        self.__key = key
        self.__pattern = pattern

    def __call__(self, images: list[MeasurementImage]) -> list[tuple[str, list[MeasurementImage]]]:
        """
        Parameters
        ----------
        images : list of MeasurementImage
            List of images to group

        Returns
        -------
        list of tuples of str and list of MeasurementImage
        """
        result: defaultdict[str, list[MeasurementImage]] = defaultdict(list)

        for im in images:
            if self.__key not in im.meta:
                raise KeyError('The image {im.file}[{im.image}] does not contain the key {self.__key}')

            value = im.meta[self.__key]
            if (m := re.match(self.__pattern, str(value))) is None:
                raise ValueError(f'The image {im.file}[{im.image}] has {self.__key} = {value!r}, '
                                 f'which does not match the pattern {self.__pattern!r}')
            try:
                group = m.group(1)
            except IndexError:
                raise ValueError(f'The pattern {self.__pattern!r} has no capturing group; '
                                 f'ByPattern requires at least one to use as the grouping key')

            result[group].append(im)

        return [(k, result[k]) for k in result]


class MeasurementGroup:
    """
    Once an instance of this class is created from an ImageGroup, its configuration is "frozen". i.e.
    no new images can be added, or no new grouping applied.

    Parameters
    ----------
    image_group : ImageGroup
    """

    def __init__(self, image_group: ImageGroup, is_subgroup: bool = False) -> None:
        """
        Constructor.
        """
        # Models to be fitted to this group, if any; see ModelFitting.add_model
        self.models: list[FittableModel] = []

        # initialize to empty list so at least one of subgroups/images is non-None,
        # fixing a class of typing bugs that assumed both of these attributes could be None
        self.__images: list[MeasurementImage] = []
        self.__subgroups = None
        if image_group.is_leaf():
            self.__images = list(image_group.images())
        else:
            self.__subgroups = [(n, MeasurementGroup(g, is_subgroup=True))
                                for n, g in image_group.subgroups()]

    def __iter__(self) -> Iterator[MeasurementImage] | Iterator[tuple[str, MeasurementGroup]]:
        """
        Returns
        -------
        iterator
        """
        if self.__subgroups:
            return iter(self.__subgroups)

        return iter(self.__images)

    def __getitem__(self, index: str | int) -> MeasurementGroup | MeasurementImage:
        """
        The subgroup with the given name or image with the given index depending on whether this is a leaf group.

        Parameters
        ----------
        index : str or int
            Subgroup name or image index

        Returns
        -------
        MeasurementGroup or MeasurementImage

        Raises
        ------
        KeyError
            If we can't find what we want
        """

        if self.__subgroups:
            try:
                return next(x for x in self.__subgroups if x[0] == index)[1]
            except StopIteration:
                raise KeyError(f'Group {index} not found')

        if isinstance(index, int):
            try:
                return self.__images[index]
            except IndexError:
                pass

        raise KeyError(f'Image #{index} not found')

    def __len__(self) -> int:
        """
        Returns
        -------
        int
            Number of subgroups, or images contained within the group
        """
        if self.__subgroups:
            return len(self.__subgroups)

        return len(self.__images)

    def is_leaf(self) -> bool:
        """
        Returns
        -------
        bool
            True if the group is a leaf group
        """
        return self.__subgroups is None

    def images(self) -> Iterator[MeasurementImage]:
        """
        Allows to iterate on the contained images

        If ``not self.is_leaf`` this returns an empty iteration.

        See Also
        --------
        is_leaf

        Returns
        -------
        iterator
        """
        return iter(self.__images)

    def subgroups(self) -> Iterator[tuple[str, MeasurementGroup]]:
        """
        Allows to iterate on the contained subgroups, if any

        If ``self.is_leaf`` this returns an empty iteration.

        See Also
        --------
        is_leaf

        Returns
        -------
        iterator
        """
        return iter(self.__subgroups or [])

    def print(self, prefix: str = '', show_images: bool = False, file: IO[str] | None = None) -> None:
        """
        Print a human-readable representation of the group.

        Parameters
        ----------
        prefix : str
            Print each line with this prefix. Used internally for indentation.
        show_images : bool
            Show the images belonging to a leaf group.
        file : file object
            Where to print the representation. Defaults to sys.stderr
        """
        file = file or sys.stderr
        if self.__images:
            print(f'{prefix}Image List ({len(self.__images)})', file=file)
            if show_images:
                for im in self.__images:
                    print(f'{prefix}  {im}', file=file)
        if self.__subgroups:
            sub = ','.join(x for x, _ in self.__subgroups)
            print(f'{prefix}Measurement sub-groups: {sub}', file=file)
            for name, group in self.__subgroups:
                print(f'{prefix}  {name}:', file=file)
                group.print(prefix + '    ', show_images, file=file)

    def __str__(self) -> str:
        """
        Returns
        -------
        str
            A human-readable representation of the group
        """
        string = StringIO()
        self.print(show_images=True, file=string)
        return string.getvalue()


ImageSelector: TypeAlias = int | str | None
"""
Which image within a file to use: an index, a name, or None for the only one

A name is whatever the format calls one: an ASDF tree path, a FITS EXTNAME.
"""


def _one_selector(selector: ImageSelector, hdu: int | None,
                  what: str) -> ImageSelector:
    """
    Reconcile a selector with the older `<what>_hdu` spelling of an index

    Raises
    ------
    TypeError
        If both were given.
    """

    if hdu is None:
        return selector

    if selector is not None:
        raise TypeError(f'pass either {what} or {what}_hdu, not both')

    return hdu


def _fits_hdu_of(fits_file: FitsFile, selector: ImageSelector) -> int:
    """Return the HDU index that a selector names in a FITS file"""

    if selector is None:
        return fits_file.hdu_list[0]

    if isinstance(selector, int):
        return selector

    names = list(fits_file.image_names)
    if selector not in names:
        raise KeyError(f'{fits_file.filename} has no image named {selector!r}; '
                       f'it has {names}')

    return fits_file.hdu_list[names.index(selector)]


def _filename_of(image_file: str | cpp.ImageFile) -> str:
    """
    Helper to get the path of an image file given either as a path or as an
    `ImageFile`
    """

    if isinstance(image_file, cpp.ImageFile):
        return image_file.filename

    return image_file
