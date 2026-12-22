# Imagem de teste do riscv-tools: a imagem ci-elf do insper-riscv/Infra (GHDL,
# o GCC RISC-V com picolibc, um Spike corrigido e o uv, nos caminhos da
# instalação das workstations) mais as dependências deste projeto.
#
#   docker build -t riscv-tools-tests .
#   docker run --rm --security-opt=no-new-privileges --cap-drop all \
#     -v "$PWD:/workspace" riscv-tools-tests              # suíte toda
#   docker run --rm --security-opt=no-new-privileges --cap-drop all \
#     -v "$PWD:/workspace" riscv-tools-tests tests/test_sim_runner.py -v

ARG TOOLCHAIN_IMAGE=ghcr.io/insper-riscv/ci-elf:latest
FROM ${TOOLCHAIN_IMAGE}

# libatomic1: biblioteca de que o node baixado pelo pyright precisa.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libatomic1 \
 && rm -rf /var/lib/apt/lists/*

ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_INSTALL_DIR=/opt/python \
    UV_LINK_MODE=copy \
    RUFF_NO_CACHE=true \
    COVERAGE_FILE=/tmp/.coverage \
    PYTEST_ADDOPTS="--cov --cov-report=term:skip-covered" \
    RISCV_TOOLS_REQUIRE_TOOLS=1

# A imagem já traz as dependências e o node do pyright; uma execução só
# instala o próprio projeto.
WORKDIR /workspace
COPY .python-version pyproject.toml uv.lock ./
RUN uv python install \
 && uv sync --frozen --group dev --no-install-project \
 && /opt/venv/bin/pyright --version

ENTRYPOINT ["uv", "run", "--frozen", "--group", "dev", "pytest", "-p", "no:cacheprovider"]
CMD ["-q"]
