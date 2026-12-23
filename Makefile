PY ?= python3
export PYTHONPATH := src

.PHONY: help install data run sample test bi clean all

help:
	@echo "make install  - install python dependencies"
	@echo "make data     - download and stage the raw workbook (~45 MB, one time)"
	@echo "make run      - full pipeline against the real 1.07M-row dataset"
	@echo "make sample   - pipeline against the committed 30k-row sample (fast, for CI)"
	@echo "make test     - run the pytest suite"
	@echo "make bi       - export marts as CSV for Power BI"
	@echo "make clean    - delete generated data, database and reports"

install:
	$(PY) -m pip install -r requirements.txt

data:
	$(PY) -c "from retail_dwh import extract; extract.download_raw()"

run:
	$(PY) -m retail_dwh.pipeline --source full

sample:
	$(PY) -m retail_dwh.pipeline --source sample --db data/warehouse_sample.duckdb

test:
	$(PY) -m pytest

bi:
	$(PY) powerbi/export_for_bi.py

clean:
	rm -rf data/raw data/staging data/*.duckdb data/*.duckdb.wal reports/*.json powerbi/data
