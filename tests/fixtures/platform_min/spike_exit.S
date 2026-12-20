/* O que a memória de boot faz no fim de um teste, para o ELF do Spike.
 *
 * No hardware, rv32_wait_restart é código da memória de boot num endereço
 * fixo (rv32im-fpga.specs), e a imagem do teste não tem nada ali. O Spike
 * roda só a imagem do teste, e este arquivo, ligado apenas nesse ELF
 * (compilado com -DRV32_SPIKE, que deixa o endereço fixo fora do link,
 * ver emulator.sources no config.yaml), fornece a rotina. O teste já
 * escreveu tohost, onde o Spike para, e só precisa esperar.
 *
 * tohost e fromhost, que o Spike procura pelo nome, são as palavras que a
 * ROM de boot reserva no topo da RAM (ver boot_memory.S), como símbolos
 * absolutos. Este arquivo não ocupa espaço no ELF, e todo endereço nele, e
 * portanto num golden, é o da imagem que o hardware carrega.
 */
    .equ tohost, 0x0002FFF0
    .equ fromhost, 0x0002FFF8
    .global tohost
    .global fromhost

    .section .text
    .global rv32_wait_restart
rv32_wait_restart:
1:  j    1b
