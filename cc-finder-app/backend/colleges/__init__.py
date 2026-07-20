"""College registry. To add a college later, import its adapter and add one line."""
from .rsccd import RSCCDAdapter
# from .ohlone import OhloneAdapter   # <-- add when built

_ADAPTERS = {
    RSCCDAdapter.meta.key: RSCCDAdapter,
    # OhloneAdapter.meta.key: OhloneAdapter,
}


def get_adapter(key: str):
    if key not in _ADAPTERS:
        raise KeyError(f"Unknown college '{key}'. Available: {list(_ADAPTERS)}")
    return _ADAPTERS[key]()


def list_colleges():
    return [
        {"key": cls.meta.key, "name": cls.meta.name, "campuses": cls.meta.campuses}
        for cls in _ADAPTERS.values()
    ]
