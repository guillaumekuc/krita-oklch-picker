from krita import DockWidgetFactory, DockWidgetFactoryBase, Krita

from .docker import OklchDocker

Krita.instance().addDockWidgetFactory(
    DockWidgetFactory("oklch_picker", DockWidgetFactoryBase.DockRight, OklchDocker))
