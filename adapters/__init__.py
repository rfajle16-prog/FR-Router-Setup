import importlib
import importlib.util
import os
from adapters.base import RouterAdapter
from adapters.tplink_agile import TPLinkAgileAdapter

BUILTIN_ADAPTERS = [
    TPLinkAgileAdapter,
]


def load_custom_adapters():
    importlib.invalidate_caches()
    custom_classes = []
    custom_dir = os.path.join(os.path.dirname(__file__), "custom")
    if not os.path.isdir(custom_dir):
        return custom_classes
    for fname in sorted(os.listdir(custom_dir)):
        if fname.endswith("_adapter.py"):
            fpath = os.path.join(custom_dir, fname)
            mod_name = f"adapters.custom.{fname[:-3]}"
            spec = importlib.util.spec_from_file_location(mod_name, fpath)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                for attr in dir(mod):
                    obj = getattr(mod, attr)
                    if (
                        isinstance(obj, type)
                        and issubclass(obj, RouterAdapter)
                        and obj is not RouterAdapter
                        and obj not in BUILTIN_ADAPTERS
                    ):
                        custom_classes.append(obj)
    return custom_classes


def get_all_adapters():
    return load_custom_adapters() + BUILTIN_ADAPTERS


def select_adapter(base_url, html, headers):
    for cls in get_all_adapters():
        if cls.can_handle(html, headers):
            return cls(base_url, html)
    return None
