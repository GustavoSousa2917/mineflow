from importlib.metadata import version

import mineflow


def test_package_version():
    assert mineflow.__version__ == "0.1.0"
    assert version("mineflow") == mineflow.__version__
