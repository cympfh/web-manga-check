PYTHON ?= python3
export PYTHONPATH := $(CURDIR)

.PHONY: check serve test docker

check:
	$(PYTHON) -m web_manga_check check

serve:
	$(PYTHON) -m web_manga_check serve

test:
	$(PYTHON) -m pytest -q

docker:
	docker build -t web-manga-check .
