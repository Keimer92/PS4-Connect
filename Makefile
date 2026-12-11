.PHONY: test install dev-install run lint rpm rpm-install rpm-clean

test:
	PYTHONPATH=src python3 -m unittest discover -s tests -v

install:
	python3 -m pip install --user .

dev-install:
	python3 -m pip install --user -e .

run:
	PYTHONPATH=src python3 -m psxconnect

lint:
	PYTHONPATH=src python3 -m compileall -q src tests

rpm:
	./build-rpm.sh

rpm-install:
	./build-rpm.sh --install

rpm-clean:
	./build-rpm.sh --clean
