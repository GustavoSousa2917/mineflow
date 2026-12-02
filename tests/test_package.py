from importlib.metadata import version

import mineflow


def test_package_version():
    assert mineflow.__version__ == "0.3.0"
    assert version("mineflow") == mineflow.__version__
