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
from typing import Any, Callable, IO, ParamSpec, TypeVar

import _SourceXtractorPy as cpp

from .measurement_config import MeasurementConfig, OutputColumn, global_measurement_config
from .measurement_images import FitsFile, ImageGroup, MeasurementGroup, MeasurementImage
from .model_fitting import Engine, FittableModel, FittableParameter, ModelFitting, WindowType

Aperture = cpp.Aperture


P = ParamSpec('P')
R = TypeVar('R')
Wrapper = Callable[[Callable[..., Any]], Callable[..., Any]]


def _compat_doc_helper(copy_doc_from: Callable[..., Any]) -> Wrapper:
    """
    Decorate a method setting its docstring to the one from `copy_doc_from`
    """

    def _decorate(func: Callable[P, R]) -> Callable[P, R]:
        func.__doc__ = copy_doc_from.__doc__
        return func

    return _decorate


@_compat_doc_helper(copy_doc_from=MeasurementConfig.add_aperture_photometry)
def add_aperture_photometry(target: MeasurementImage | MeasurementGroup,
                            apertures: float | list[float]) -> list[Aperture]:
    global_measurement_config.add_measurement_image(target)
    return global_measurement_config.add_aperture_photometry(target, apertures)


@_compat_doc_helper(copy_doc_from=MeasurementConfig.print_measurement_images)
def print_measurement_images(file: IO[str] | None = None) -> None:
    global_measurement_config.print_measurement_images(file)


@_compat_doc_helper(copy_doc_from=MeasurementConfig.load_fits_image)
def load_fits_image(image: str, psf: str | list[str] | None = None,
                    weight: str | FitsFile | list[FitsFile] | list[str] | None = None,
                    **kwargs: Any) -> ImageGroup:
    return global_measurement_config.load_fits_image(image, psf, weight, **kwargs)


@_compat_doc_helper(copy_doc_from=MeasurementConfig.load_fits_images)
def load_fits_images(images: str | list[str], psfs: list[str] | None = None,
                     weights: list[str] | None = None, **kwargs: Any) -> ImageGroup:
    return global_measurement_config.load_fits_images(images, psfs, weights, **kwargs)


@_compat_doc_helper(copy_doc_from=MeasurementConfig.load_asdf_image)
def load_asdf_image(image: str, psf: str | None = None,
                    weight: str | cpp.ImageFile | None = None, *,
                    image_name: str = '', weight_name: str = '',
                    wcs_name: str = '', **kwargs: Any) -> ImageGroup:
    return global_measurement_config.load_asdf_image(
        image, psf, weight, image_name=image_name, weight_name=weight_name,
        wcs_name=wcs_name, **kwargs)


@_compat_doc_helper(copy_doc_from=MeasurementConfig.load_asdf_images)
def load_asdf_images(images: str | list[str], psfs: list[str] | None = None,
                     weights: list[str] | None = None, *,
                     image_name: str = '', image_names: list[str] | None = None,
                     weight_name: str = '', weight_names: list[str] | None = None,
                     wcs_name: str = '', wcs_names: list[str] | None = None,
                     **kwargs: Any) -> ImageGroup:
    return global_measurement_config.load_asdf_images(
        images, psfs, weights, image_name=image_name, image_names=image_names,
        weight_name=weight_name, weight_names=weight_names,
        wcs_name=wcs_name, wcs_names=wcs_names, **kwargs)


@_compat_doc_helper(copy_doc_from=MeasurementConfig.load_asdf_data_cube)
def load_asdf_data_cube(image: str, psf: str | list[str] | None = None,
                        weight: str | list[str] | None = None, *,
                        image_name: str = '', weight_name: str = '',
                        wcs_name: str = '', **kwargs: Any) -> ImageGroup:
    return global_measurement_config.load_asdf_data_cube(
        image, psf, weight, image_name=image_name, weight_name=weight_name,
        wcs_name=wcs_name, **kwargs)


@_compat_doc_helper(copy_doc_from=MeasurementConfig.load_fits_data_cube)
def load_fits_data_cube(image: str, psf: str | list[str] | None = None,
                        weight: str | list[FitsFile] | None = None, image_cube_hdu: int = -1,
                        weight_cube_hdu: int = -1, **kwargs: Any) -> ImageGroup:
    return global_measurement_config.load_fits_data_cube(image, psf, weight, image_cube_hdu,
                                                         weight_cube_hdu, **kwargs)


@_compat_doc_helper(copy_doc_from=MeasurementConfig.print_output_columns)
def print_output_columns(file: IO[str] | None = None) -> None:
    global_measurement_config.print_output_columns(file)


@_compat_doc_helper(copy_doc_from=MeasurementConfig.add_output_column)
def add_output_column(name: str, params: OutputColumn) -> None:
    global_measurement_config.add_output_column(name, params)


@_compat_doc_helper(copy_doc_from=ModelFitting.add_prior)
def add_prior(param: FittableParameter, value: float, sigma: float) -> None:
    global_measurement_config.model_fitting.add_prior(param, value, sigma)


@_compat_doc_helper(copy_doc_from=ModelFitting.add_model)
def add_model(group: MeasurementGroup, model: FittableModel) -> None:
    global_measurement_config.add_measurement_image(group)
    global_measurement_config.model_fitting.add_model(group, model)


@_compat_doc_helper(copy_doc_from=ModelFitting.set_engine)
def set_engine(engine: Engine) -> None:
    global_measurement_config.model_fitting.set_engine(engine)


@_compat_doc_helper(copy_doc_from=ModelFitting.set_max_iterations)
def set_max_iterations(max_iter: int) -> None:
    global_measurement_config.model_fitting.set_max_iterations(max_iter)


@_compat_doc_helper(copy_doc_from=ModelFitting.set_meta_iteration_stop)
def set_meta_iterations(max_iter: int) -> None:
    global_measurement_config.model_fitting.set_meta_iterations(max_iter)


@_compat_doc_helper(copy_doc_from=ModelFitting.set_meta_iteration_stop)
def set_meta_iteration_stop(stop: float) -> None:
    global_measurement_config.model_fitting.set_meta_iteration_stop(stop)


@_compat_doc_helper(copy_doc_from=ModelFitting.set_deblend_factor)
def set_deblend_factor(factor: float) -> None:
    global_measurement_config.model_fitting.set_deblend_factor(factor)


@_compat_doc_helper(copy_doc_from=ModelFitting.set_modified_chi_squared_scale)
def set_modified_chi_squared_scale(scale: float) -> None:
    global_measurement_config.model_fitting.set_modified_chi_squared_scale(scale)


@_compat_doc_helper(copy_doc_from=ModelFitting.use_iterative_fitting)
def use_iterative_fitting(use: bool) -> None:
    global_measurement_config.model_fitting.use_iterative_fitting(use)


@_compat_doc_helper(copy_doc_from=ModelFitting.set_window_type)
def set_window_type(window_type: WindowType) -> None:
    global_measurement_config.model_fitting.set_window_type(window_type)


@_compat_doc_helper(copy_doc_from=ModelFitting.set_ellipse_scale)
def set_ellipse_scale(ellipse_scale: float) -> None:
    global_measurement_config.model_fitting.set_ellipse_scale(ellipse_scale)


@_compat_doc_helper(copy_doc_from=ModelFitting.set_show_fitting_areas)
def set_show_fitting_areas(show_fitting_areas: bool) -> None:
    global_measurement_config.model_fitting.set_show_fitting_areas(show_fitting_areas)
