"""Padrões para construir e rodar a certificação arquitetural ACT4.

Sobrescritos em `act:` no config.yaml de um projeto.
"""

from typing import Any

DEFAULTS: dict[str, dict[str, Any]] = {
    "act": {
        # O vendor/riscv-arch-test, o próprio framework ACT4, é um
        # submódulo git fixado (veja o AGENTS.md: "config/*/ci.yaml plus
        # each run_cmd.txt"), relativo à raiz do projeto.
        "vendor_dir": "vendor/riscv-arch-test",
        # A configuração de alvo ACT4 do projeto (test_config.yaml),
        # específica dele e sem padrão razoável.
        "target_config": None,
        # Lista de extensões separada por vírgulas, repassada ao
        # `make ... EXTENSIONS=` do ACT4.
        "extensions": "I,M",
        # Equivale ao -j do `make` (0 detecta o número de CPUs, o padrão
        # do próprio ACT4; veja vendor/riscv-arch-test/Makefile: JOBS).
        "jobs": 0,
        # Mesclado sobre sim.parameters (veja certify.run_suite), vazio
        # por padrão, já que quase todo sim.parameters (INSTR_FILE,
        # boot_memory_addr_width, ...) é o que o ACT4 também quer. Só é
        # preciso para sobrescrever o que as imagens maiores do ACT4
        # pedem diferente (tipicamente instr_addr_width/data_addr_width
        # dimensionados pelo orçamento real de memória de instruções e
        # de dados, pequeno demais para a cobertura combinatória de um
        # teste arquitetural oficial). Veja no config.yaml do projeto se
        # e como ele usa isto.
        "sim_parameters": {},
        # Testes que reescrevem o próprio código rodam numa variante do
        # alvo cujo linker script põe o corpo do teste em memória
        # gravável (veja certify.core.suite_elfs): os nomes dos ELF, o
        # test_config.yaml da variante e as extensões que ela constrói
        # (as do próprio alvo quando vazio). Sem data_tests a execução
        # usa só o alvo.
        "data_tests": [],
        "data_target_config": None,
        "data_extensions": None,
    },
}
