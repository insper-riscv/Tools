"""As falhas que a linha de comando relata sem traceback."""

import subprocess

import ruamel.yaml
import yaml

# O que as etapas de um comando lançam quando o projeto, um arquivo ou
# uma ferramenta está errado. O resto é defeito e mantém o traceback.
EXPECTED: tuple[type[Exception], ...] = (
    OSError,
    ValueError,
    RuntimeError,
    subprocess.CalledProcessError,
    yaml.YAMLError,
    ruamel.yaml.YAMLError,
)
