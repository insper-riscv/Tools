"""Define os padrões para compilar e programar o bitstream Quartus base.

O config.yaml de um projeto os substitui em `quartus:`;
project_dir/project_name/sof_file/instr_mif_target são específicos de
cada projeto, sem um padrão genérico que faça sentido.
"""

DEFAULTS = {
    "quartus": {
        "project_dir": None,
        "project_name": None,
        "sof_file": None,
        "instr_mif_target": None,
        # Quando definido (`platform`, `out` e, opcionalmente,
        # `boards_dir` e `chips_dir`), `program` grava o projeto daquela
        # plataforma com `board generate` antes de compilá-lo, de modo
        # que o projeto nunca é um arquivo escrito à mão.
        "generate": None,
        # Diretórios em que a compilação incremental do quartus_sh
        # guarda cache, apagados antes de cada compilação, porque o
        # init_file de uma megafunção de memória de instruções é um
        # parâmetro de
        # texto, e não um fonte acompanhado do projeto: mudá-lo NÃO
        # invalida o cache por si só.
        "stale_cache_dirs": [
            "db",
            "incremental_db",
            "output_files",
            "simulation",
        ],
    },
}
