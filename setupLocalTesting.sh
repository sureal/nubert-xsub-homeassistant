$(brew --prefix python@3.13)/bin/python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements_test.txt
pytest

