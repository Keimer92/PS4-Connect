.PHONY: test install dev-install run lint

test:
	PYTHONPATH=src python3 -m unittest discover -s tests -v

install:
	python3 -m pip install --user .

dev-install:
	python3 -m pip install --user -e .

run:
	PYTHONPATH=src python3 -m ps4connect

lint:
	PYTHONPATH=src python3 -m compileall -q src tests
