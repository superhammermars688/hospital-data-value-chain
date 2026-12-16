# Hospital Data Value Chain: common tasks.
# Run inside the project's Python environment (see README.md, "Run it yourself").

PYTHON ?= python
HDVC   ?= hdvc

.PHONY: help install check demo full scenarios web all platform validate-hl7 test lint clean

help:            ## List the tasks
	@grep -E '^[a-z0-9-]+:.*##' $(MAKEFILE_LIST) | sed 's/:.*## /\t/'

install:         ## Install the package with development tools
	$(PYTHON) -m pip install -e ".[dev]"

check:           ## Validate the configuration
	$(HDVC) check

demo:            ## Generate the demo scale (one winter month)
	$(HDVC) run --scale demo

full:            ## Generate the full year
	$(HDVC) run --scale full

scenarios:       ## Run the D8 scenarios of the full year
	$(HDVC) scenarios --scale full

web:             ## Write the website data of the full year and build the site (web/out)
	$(HDVC) export-web --scale full
	tools/web_build.sh

all: full scenarios web  ## The full year, its scenarios and the website

platform:        ## Rebuild the data platform (L4) and the BI export of the demo scale
	$(HDVC) platform --scale demo

validate-hl7:    ## Strictly validate every HL7 message of the full scale
	$(HDVC) validate-hl7 --scale full

test:            ## Run the tests
	$(PYTHON) -m pytest -q

lint:            ## Check code style
	$(PYTHON) -m ruff check src tests

clean:           ## Remove generated data and caches (keeps data/README.md)
	rm -rf data/demo data/full .pytest_cache .ruff_cache
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +
	find . -name '._*' -type f -delete
