"""Padrões para escrever uma imagem de instruções por JTAG."""

from typing import Any

DEFAULTS: dict[str, dict[str, Any]] = {
    "quartus": {
        # Índice(s) das instâncias que o In-System Memory Content Editor
        # do Quartus atribui ao(s) acesso(s) de depuração da ROM, na
        # ordem de declaração no projeto. [0] é o caso comum (uma única
        # memória de instruções instanciada primeiro); um projeto com
        # mais de uma cópia física da memória de instruções (ver a
        # docstring de
        # rom_writer.write_rom) lista todas aqui, na ordem em que todas
        # devem ser mantidas em sincronia. quartus.instr_mem_names,
        # quando definido, tem prioridade sobre estes índices.
        "instr_mem_instances": [0],
        # Como a imagem da memória de instruções é escrita: "mem_edit"
        # (o In-System Memory Content Editor, uma escrita por instância
        # acima), "jtag_loader" (o carregador da memória de instruções
        # do repositório Memory: uma única cópia, escrita com o núcleo
        # parado, que reinicia sozinho a partir da memória de boot),
        # "nor_program" (banco NOR) ou "sdram_debug" (memória de
        # instruções na SDRAM, escrita pela porta de debug dela).
        "instr_write_method": "mem_edit",
    },
    "memory": {
        # profundidade da memória de instruções (em palavras),
        # específica do projeto. É a profundidade do .mif que a
        # compilação gera para o programa.
        "instr_words": None,
    },
}
