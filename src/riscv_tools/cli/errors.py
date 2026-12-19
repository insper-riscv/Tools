"""The failures the command line reports without a traceback."""

import subprocess

import ruamel.yaml
import yaml

# What the steps of a command raise when the project, a file or a tool
# is wrong. Anything else is a defect and keeps its traceback.
EXPECTED: tuple[type[Exception], ...] = (
    OSError,
    ValueError,
    RuntimeError,
    subprocess.CalledProcessError,
    yaml.YAMLError,
    ruamel.yaml.YAMLError,
)
