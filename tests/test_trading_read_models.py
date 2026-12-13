"""Lock the existing read-only guarantee for trading read models.

Subclasses of ``ReadOnlyTradingModel`` are discovered by introspection.
This module does not keep a hand-written subclass list, and it does not
read or write a database: each check builds an unsaved instance.
"""

import pytest
from django.apps import apps

from core.models import DustSignalReview, ManualCorrection
from core.trading_models import ReadOnlyTradingModel

READ_ONLY_MESSAGE = "Trading bot tables are read-only from the Django dashboard."


def discover_read_only_trading_subclasses():
    """Return every subclass of ``ReadOnlyTradingModel``.

    The base module is imported so its class bodies run. Names then come from
    a recursive ``__subclasses__()`` walk and from the Django app registry.
    """
    import core.trading_models  # noqa: F401

    found = {}

    def walk(cls):
        for subclass in cls.__subclasses__():
            found[id(subclass)] = subclass
            walk(subclass)

    walk(ReadOnlyTradingModel)

    registry_models = []
    for model_map in apps.all_models.values():
        registry_models.extend(model_map.values())
    registry_models.extend(
        apps.get_models(include_auto_created=True, include_swapped=True)
    )
    for model in registry_models:
        if (
            isinstance(model, type)
            and issubclass(model, ReadOnlyTradingModel)
            and model is not ReadOnlyTradingModel
        ):
            found[id(model)] = model

    return tuple(
        sorted(found.values(), key=lambda model: (model.__module__, model.__name__))
    )


def pytest_generate_tests(metafunc):
    if "read_only_trading_model" not in metafunc.fixturenames:
        return
    subclasses = discover_read_only_trading_subclasses()
    metafunc.parametrize(
        "read_only_trading_model",
        subclasses,
        ids=[model.__name__ for model in subclasses],
    )


def test_read_only_trading_subclasses_are_discovered():
    subclasses = discover_read_only_trading_subclasses()
    names = [model.__name__ for model in subclasses]
    print("ReadOnlyTradingModel subclasses: " + ", ".join(names))
    assert subclasses, "ReadOnlyTradingModel introspection found no subclasses"


def test_read_only_trading_model_refuses_writes(read_only_trading_model):
    model = read_only_trading_model
    assert model._meta.abstract is False, model.__name__
    assert model._meta.managed is False, model.__name__

    instance = model()
    for method_name in ("save", "delete"):
        with pytest.raises(RuntimeError) as caught:
            getattr(instance, method_name)()
        assert type(caught.value) is RuntimeError
        assert str(caught.value) == READ_ONLY_MESSAGE


def test_dust_signal_review_and_manual_correction_are_unmanaged():
    assert DustSignalReview._meta.managed is False
    assert ManualCorrection._meta.managed is False
