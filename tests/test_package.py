from importlib.metadata import version

import mineflow


def test_package_version():
    assert mineflow.__version__ == "1.0.0"
    assert version("mineflow") == mineflow.__version__
