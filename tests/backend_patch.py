"""Replace a service wherever the backend uses it, whichever module it was imported into."""
from contextlib import ExitStack
import sys
from unittest.mock import patch

from pcbuilder.shops import market_catalog


class ServicePatch:
    def __init__(self, target, name, *args, **kwargs):
        self.target, self.name = target, name
        self.args, self.kwargs = args, kwargs
        self.stack = None

    def start(self):
        self.stack = ExitStack()
        original = getattr(self.target, self.name)
        result = self.stack.enter_context(patch.object(self.target, self.name, *self.args, **self.kwargs))
        for key, module in list(sys.modules.items()):
            if key.startswith('pcbuilder.') and module is not self.target and vars(module).get(self.name) is original:
                self.stack.enter_context(patch.object(module, self.name, result))
        forget_estimates()
        return result

    def stop(self):
        if self.stack:
            self.stack.close()
            forget_estimates()

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()


def forget_estimates():
    """Estimates of the real services must not answer for replaced ones, nor the other way round."""
    fps = sys.modules.get('pcbuilder.performance.fps')
    if fps:
        fps._fps_cache.clear()


def patch_saved_products(rows=()):
    """Replace the saved products of every part type, and with them whatever the services prepare from them."""
    replacement = market_catalog.SavedProducts(tuple(rows), object())
    return patch.object(market_catalog, 'saved_inventory', lambda part_type: replacement)


def patch_backend(target, name, *args, **kwargs):
    if getattr(target, '__name__', '') == 'services':
        return ServicePatch(target, name, *args, **kwargs)
    return patch.object(target, name, *args, **kwargs)
