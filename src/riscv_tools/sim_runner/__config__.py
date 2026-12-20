"""Define os valores padrão para conduzir a simulação cocotb/GHDL.

São sobrescritos em `sim:` no config.yaml de um projeto.
"""

from typing import Any

DEFAULTS: dict[str, dict[str, Any]] = {
    "sim": {
        # Entidade VHDL de topo que o GHDL elabora e à qual o cocotb se
        # liga; é específica do projeto, sem padrão razoável.
        "toplevel": None,
        # Arquivos VHDL, em ordem de dependência, específicos do
        # projeto, sem padrão razoável.
        "vhdl_sources": None,
        # Componentes dos manifestos `provides` cujos arquivos são as
        # fontes, em ordem de dependência, no lugar de vhdl_sources (por
        # exemplo [Project/x_map, Platform/modular_sim_top]).
        "targets": [],
        # Variante dos componentes de `targets` (`asic` troca as
        # memórias e os pinos pelos feitos de macros); vazio os usa como
        # estão listados.
        "variant": "",
        # O módulo de teste cocotb do próprio projeto (por exemplo
        # "sim.test_c_program"); ele conhece a hierarquia de sinais real
        # do DUT (os handles dos vetores da memória de instruções e da
        # memória de dados, os nomes de clk/rst), que este pacote não
        # tem como saber, e consulta o tohost da mesma forma que o
        # módulo htif faz no hardware real. Sem padrão razoável.
        "test_module": None,
        # VHDL-2008 (IEEE Std 1076-2008), o dialeto mais novo que o
        # Quartus aceita (só VHDL93 e VHDL_2008), para que a simulação e
        # a síntese usem o mesmo.
        "ghdl_std": "08",
        # Generics VHDL a definir no toplevel no passo de execução do
        # GHDL (veja sim_runner.run_test). Por exemplo, um projeto cujo
        # modelo de memória de instruções só de simulação carrega a
        # imagem do programa por um generic `INSTR_FILE` (em vez das
        # variáveis INSTR_HEX/TEST_NAME do sim_runner) define aqui
        # {"INSTR_FILE": "{hex_path}"}. Os modelos podem usar
        # {hex_path} e {mif_path} (a imagem deste teste, a que sim.image
        # selecionar; a outra fica vazia) e {boot_memory_hex_path} e
        # {boot_memory_mif_path} (as da memória de boot, iguais para
        # todos os testes). Veja run_suite. Vazio por padrão, porque a
        # maioria dos toplevels não precisa de generic sobrescrito.
        "parameters": {},
        # Texto do config_pkg do perfil (a base e as extensões do núcleo
        # são constantes desse pacote, e não generics do toplevel). O
        # `platform sync` o escreve a partir da plataforma, e o runner o
        # compila no lugar do config_pkg.vhd de vhdl_sources. Vazio
        # mantém o arquivo como está.
        "config_pkg": "",
        # Formato do .hex que a simulação carrega: "words" é uma palavra
        # de 32 bits por linha, com palavras zero no começo para que um
        # programa ligado acima do endereço 0 caia no índice de palavra
        # real; "verilog" é o que o `objcopy -O verilog` escreve, com
        # linhas `@<endereço de palavra>` e quatro palavras por linha,
        # então o modelo de memória que o carrega precisa entender os
        # dois.
        "hex_format": "words",
        # Qual imagem a simulação carrega e, assim, qual manifesto o
        # `sim` lê por padrão: "hex" é <build_dir>/sim/manifest.json (do
        # `compile --emit hex`), "mif" é <build_dir>/real/manifest.json
        # (do `compile --emit mif`), as mesmas imagens que o hardware
        # carrega. Com "mif", o `sim` também gera o .mif da memória de
        # boot (`{boot_memory_mif_path}` abaixo).
        "image": "hex",
        # Argumentos extras para os passos de análise, elaboração e
        # execução do GHDL, por exemplo ["-fsynopsys", "-fexplicit"]
        # para uma biblioteca de simulação de fabricante que os exige.
        "ghdl_flags": [],
        # Bibliotecas VHDL a analisar uma vez por execução do `sim`,
        # antes de vhdl_sources, como
        # {nome da biblioteca: [arquivos fonte]}
        # (por exemplo a altera_mf do Quartus, para um toplevel que
        # instancia o IP de memória dele). `$VAR` e `${VAR}` num caminho
        # são substituídos pelo ambiente; variável não definida é erro.
        "libraries": {},
        # Arquivos copiados para o diretório de execução de cada teste
        # (o diretório de trabalho do simulador) antes de ele rodar,
        # como {nome do arquivo: origem}, para um design que abre um
        # arquivo por um nome fixo (por exemplo o `init_file` de uma
        # altsyncram). A origem é um modelo; os nomes estão em
        # `parameters`.
        "run_files": {},
        # Variáveis de ambiente extras para o módulo de teste do
        # projeto, como {nome: modelo}; os mesmos modelos de
        # `parameters`.
        "env": {},
        # Diretórios (relativos à raiz do projeto) postos no caminho de
        # busca de módulos do módulo de teste da simulação, para que
        # `test_module` possa ficar fora do projeto, por exemplo no
        # repositório de plataforma que um config estende com
        # `extends:`.
        "python_path": [],
    },
}
