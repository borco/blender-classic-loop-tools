# Needs GNU make, uv, and Blender 5.3 or later.
# If blender isn't on your PATH, set its path in local.mk (not committed):
#   BLENDER = C:/path/to/blender.exe
-include local.mk
BLENDER ?= blender

SOURCE = classic_loop_tools

.PHONY: all check format test build clean

all: check test build

# Check style, type hints and docstrings.
check:
	uv run ruff check
	uv run ruff format --check

# Fix what ruff can fix by itself.
format:
	uv run ruff check --fix
	uv run ruff format

# Run the headless tests with Blender's default settings.
test:
	"$(BLENDER)" --background --factory-startup --python-exit-code 1 --python tests/test_classic_loop_tools.py

# Check the manifest and make dist/classic_loop_tools-<version>.zip.
build:
	mkdir -p dist
	"$(BLENDER)" --factory-startup --command extension validate $(SOURCE)
	"$(BLENDER)" --factory-startup --command extension build --source-dir $(SOURCE) --output-dir dist

clean:
	rm -rf dist
