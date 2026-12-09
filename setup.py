# Lets `pip install -e .` work with old pip/setuptools too (e.g. macOS system Python 3.9 ships pip 21).
from setuptools import setup

setup(
    name="macro-momentum",
    version="0.1.0",
    description="ECO 472: replication of Brooks (2017) macro momentum, team data and code",
    python_requires=">=3.9",
    package_dir={"": "src"},
    py_modules=["load", "portfolio", "evaluate", "aqr", "robustness"],
    install_requires=["pandas>=1.5", "pyarrow>=10", "numpy", "statsmodels", "openpyxl"],
)
