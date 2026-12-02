"""
Test the model fitting configuration classes.
"""

import pytest

from sourcextractor.config.model_fitting import ComputeGraphModel, ConstantParameter


def compute_graph_model(params=None):
    return ComputeGraphModel('model.onnx', 0, 0, 1, params)


@pytest.fixture
def params():
    """Model parameters including all the reserved ones"""
    return {
        '_scale': ConstantParameter(2),
        '_aspect_ratio': ConstantParameter(0.5),
        '_angle': ConstantParameter(0.3),
        'value': 7,
    }


class TestComputeGraphModel:
    def test_constructor_preserves_input_and_reserved_parameters(self, params):
        """
        Construction used to pop the reserved parameters out of the caller's
        dict, so a second model built from it silently lost them
        """
        original = dict(params)
        first = compute_graph_model(params)
        second = compute_graph_model(params)

        assert params == original
        for model in (first, second):
            assert model.scale is params['_scale']
            assert model.aspect_ratio is params['_aspect_ratio']
            assert model.angle is params['_angle']
            assert set(model.params) == {'value'}
            assert isinstance(model.params['value'], ConstantParameter)

        params['value'] = 99
        second.params['extra'] = ConstantParameter(3)
        assert 'extra' not in first.params
        assert first.params is not second.params
        assert first.params is not params

    def test_default_parameter_dictionaries_are_independent(self):
        first = ComputeGraphModel('model.onnx', 0, 0, 1)
        second = ComputeGraphModel('model.onnx', 0, 0, 1)

        first.params['value'] = ConstantParameter(4)
        assert second.params == {}
