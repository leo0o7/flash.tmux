PYTHON ?= python3

.PHONY: test check unit integration

test: check unit integration

check:
	sh -n flash.tmux
	$(PYTHON) -m py_compile scripts/flash.py tests/*.py

unit:
	$(PYTHON) -m unittest discover -s tests

integration:
	tmux -V
	$(PYTHON) -m unittest discover -v -s tests -p 'integration_*.py'
