.PHONY: help deps fetch data pipeline test api dashboard clean

PY ?= python

help:
	@echo "make deps       pip install project + dev extras"
	@echo "make data       download Chengdu phase-1 + phase-2 benchmark slice"
	@echo "make pipeline   build features, train and evaluate"
	@echo "make test       run unittest suite"
	@echo "make api        serve FastAPI on :8000"
	@echo "make dashboard  serve interaction demo on :8501"

deps:
	$(PY) -m pip install -e '.[dev]'

data:
	$(PY) scripts/fetch_data.py --phase 1 --site chengdu --part 1
	$(PY) scripts/fetch_data.py --phase 2 --site chengdu --part all

pipeline:
	$(PY) -m ntad.pipeline --train-phase 1 --test-phase 2 --site chengdu

test:
	$(PY) -m unittest discover -s tests -v

api:
	$(PY) -m uvicorn ntad.api:app --host 127.0.0.1 --port 8000

dashboard:
	$(PY) -m uvicorn ntad.dashboard:app --host 127.0.0.1 --port 8501

clean:
	$(PY) -c "import shutil, pathlib; [shutil.rmtree(p, ignore_errors=True) for p in ['artifacts','.pytest_cache']]"
