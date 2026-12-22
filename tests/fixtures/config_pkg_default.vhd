-- =============================================================================
-- Pacote de configuração da plataforma (constantes de elaboração)
--
-- Espelho único, em VHDL, do que o platform.yaml escolhe: a base da ISA
-- (RV64, RVE), a largura do endereço físico (ADDR_BITS), os tipos
-- derivados (word_st, reg_st, addr_st, map_addr_st), uma constante HAS_* por
-- extensão, cache e periférico que interage com o núcleo, e o mapa de
-- memória em bytes. Todo módulo lê estas constantes e usa generate sobre
-- elas; extensão desligada não gera lógica.
--
-- Este arquivo traz os valores padrão (RV32I_Zicclsm, endereço de 32 bits, sem
-- periféricos), que os testes dos módulos usam. O topo de uma plataforma e
-- as provas formais trocam este arquivo, na lista de fontes, por uma versão
-- gerada com o mesmo nome de unidade e as mesmas constantes. O pacote é de
-- constantes e não genérico porque o Quartus Prime Lite recusa pacote
-- genérico.
--
-- A função check_config confere as dependências entre as constantes e falha na
-- elaboração (severity failure) quando a configuração é inválida. Ela é
-- chamada uma vez, no generate da entidade de topo da cadeia (if check_config
-- generate), e não em constante deste pacote. A função isa_string devolve o
-- nome da ISA configurada, como rv32i_zicclsm, para o relatório da elaboração.
-- =============================================================================

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.utils_pkg.all;

package config_pkg is

    -- Configuração base do processador

    -- Base de 64 bits (RV64) quando verdadeiro, de 32 bits (RV32) quando falso.
    constant RV64     : boolean := false;
    -- Base E (16 registradores) quando verdadeiro, base I (32) quando falso.
    constant RVE : boolean := false;
    -- Largura do endereço físico em bits, até XLEN, que é o valor sem address_bits na plataforma. Basta o mapa caber.
    constant ADDR_BITS : natural := 32;

    -- Constantes auxiliares derivadas da configuração base

    -- Largura em bits da palavra de dados, do PC lógico e dos registradores.
    constant XLEN     : natural := pick(RV64, 64, 32);
    -- Largura em bits do índice de registrador: 4 na base E e 5 na base I.
    constant REG_BITS : natural := pick(RVE, 4, 5);
    -- Número de registradores de uso geral, 2 elevado a REG_BITS.
    constant NUM_REGS : natural := 2 ** REG_BITS;

    -- Definições de tipos derivados da configuração base

    -- Palavra de dados de XLEN bits.
    subtype word_st is std_logic_vector((XLEN - 1) downto 0);

    -- Índice de registrador de uso geral de REG_BITS bits.
    subtype reg_st is std_logic_vector((REG_BITS - 1) downto 0);

    -- Endereço físico de ADDR_BITS bits.
    subtype addr_st is std_logic_vector((ADDR_BITS - 1) downto 0);

    -- Endereço de mapa em bytes, com um bit a mais para representar o fim exclusivo 2**ADDR_BITS.
    subtype map_addr_st is unsigned(ADDR_BITS downto 0);

    -- Ajuste do sistema de memória

    -- A memória de instruções é alcançada pelo barramento (verdadeiro) ou pela porta direta do núcleo (falso).
    constant MEM_INSTR_ON_BUS : boolean := false;
    -- A memória de dados é alcançada pelo barramento (verdadeiro) ou pela porta direta do núcleo (falso).
    constant MEM_DATA_ON_BUS  : boolean := false;
    -- Existe cache de instruções (L1I); exige MEM_INSTR_ON_BUS.
    constant MEM_L1I          : boolean := false;
    -- Existe cache de dados (L1D); exige MEM_DATA_ON_BUS.
    constant MEM_L1D          : boolean := false;

    -- Extensões de memória

    -- Acesso desalinhado à memória principal atendido em hardware (Zicclsm).
    constant ISA_ZICCLSM  : boolean := true;
    -- Extensão Zifencei (fence.i) presente.
    constant ISA_ZIFENCEI : boolean := false;
    -- Extensão Ztso (ordem de memória total store ordering) garantida.
    constant ISA_ZTSO     : boolean := false;

    -- Extensões do conjunto de instruções I

    -- Extensão Zimop (mop.r.n e mop.rr.n) presente.
    constant ISA_ZIMOP         : boolean := false;
    -- Extensão Zicond (czero.eqz e czero.nez) presente.
    constant ISA_ZICOND        : boolean := false;
    -- Extensão Zilsd (carga e escrita de pares de 32 bits) presente; só em RV32.
    constant ISA_ZILSD         : boolean := false;

    -- Extensões MISA

    -- Extensão Zmmul (só multiplicação) presente.
    constant ISA_ZMMUL         : boolean := false;
    -- Extensão M (multiplicação e divisão) presente; se true, Zmmul é ignorada.
    constant ISA_M             : boolean := false;

    -- Parâmetros de circuito e de tamanho

    -- Valores de MUL_IMPL.
    type mul_impl_t is (FPGA_DSP, ASIC_ITER, ASIC_TREE, ASIC_SYNTH);
    -- Circuito do multiplicador.
    constant MUL_IMPL   : mul_impl_t := FPGA_DSP;
    -- Base do recodificador Booth do multiplicador, 2 ou 4.
    constant MUL_RADIX  : natural := 2;
    -- Estágios de pipeline do multiplicador, de 1 a 4.
    constant MUL_STAGES : natural := 2;
    -- Valores de DIV_IMPL.
    type div_impl_t is (ITER);
    -- Circuito do divisor.
    constant DIV_IMPL   : div_impl_t := ITER;
    -- Base do divisor, 2 ou 4.
    constant DIV_RADIX  : natural := 2;
    -- Entradas de PMP (0, 16 ou 64); com alguma, exige ISA_ZICSR.
    constant PRIV_PMP_ENTRIES : natural := 0;
    -- Debug Module presente.
    constant DBG_MODULE : boolean := false;
    -- Valores de DBG_JTAG.
    type dbg_jtag_t is (NONE, PINS, VIRTUAL);
    -- Transporte JTAG do Debug Module.
    constant DBG_JTAG   : dbg_jtag_t := NONE;
    -- Gatilhos mcontrol6 de instrução ou de dado, de 0 a 8.
    constant DBG_TRIGGERS : natural := 0;
    -- Codificador de trace de instruções presente.
    constant DBG_TRACE  : boolean := false;
    -- Valores de DBG_TRACE_FORMAT.
    type dbg_trace_format_t is (ETRACE, NTRACE);
    -- Formato do trace.
    constant DBG_TRACE_FORMAT : dbg_trace_format_t := ETRACE;
    -- Valores de DBG_TRACE_SINK.
    type dbg_trace_sink_t is (RAM, SMEM, PIB, ATB);
    -- Destino do trace.
    constant DBG_TRACE_SINK : dbg_trace_sink_t := RAM;
    -- Tamanho em KiB da RAM de trace, potência de 2 ou 0.
    constant DBG_TRACE_RAM_KB : natural := 4;
    -- Valores de DBG_TRACE_RETURN_MODE.
    type dbg_trace_return_mode_t is (NONE, COUNTER, PARTIAL, FULL);
    -- Modo de retorno implícito.
    constant DBG_TRACE_RETURN_MODE : dbg_trace_return_mode_t := NONE;
    -- Expoente do tamanho da pilha ou do contador de retorno, de 0 a 7.
    constant DBG_TRACE_RETURN_STACK : natural := 0;
    -- Bits de índice do preditor de desvios do codificador, de 0 a 7.
    constant DBG_TRACE_BPRED_BITS : natural := 0;
    -- Bits de índice da cache de destinos de salto, de 0 a 7.
    constant DBG_TRACE_JTC_BITS : natural := 0;
    -- Largura do carimbo de tempo do trace.
    constant DBG_TRACE_TIME_BITS : natural := 0;
    -- Largura do contexto nos pacotes da E-Trace, ou 0 sem contexto.
    constant DBG_TRACE_CONTEXT_BITS : natural := 0;
    -- Trace de dados presente.
    constant DBG_TRACE_DATA : boolean := false;
    -- Largura em bits da saída paralela de trace.
    constant DBG_TRACE_PIB_WIDTH : natural := 0;
    -- Valores de DBG_TRACE_NTRACE_MODE.
    type dbg_trace_ntrace_mode_t is (BTM, HTM, BOTH);
    -- Modos do N-Trace.
    constant DBG_TRACE_NTRACE_MODE : dbg_trace_ntrace_mode_t := BOTH;
    -- Valores de DBG_TRACE_CONNECTOR.
    type dbg_trace_connector_t is (NONE, MIPI20, MICTOR38);
    -- Conector de trace da placa.
    constant DBG_TRACE_CONNECTOR : dbg_trace_connector_t := NONE;

    -- Extensões de manipulação de bits

    -- Extensão B presente; exige ISA_ZBA, ISA_ZBB e ISA_ZBS.
    constant ISA_B             : boolean := false;
    -- Extensão Zba (geração de endereços) presente.
    constant ISA_ZBA           : boolean := false;
    -- Extensão Zbb (manipulação básica de bits) presente.
    constant ISA_ZBB           : boolean := false;
    -- Extensão Zbs (instruções de um bit) presente.
    constant ISA_ZBS           : boolean := false;
    -- Extensão Zbc (multiplicação sem transporte) presente; exige ISA_ZBKC, que ela contém.
    constant ISA_ZBC           : boolean := false;
    -- Extensão Zbkb (manipulação de bits para criptografia) presente.
    constant ISA_ZBKB          : boolean := false;
    -- Extensão Zbkc (multiplicação sem transporte para criptografia) presente.
    constant ISA_ZBKC          : boolean := false;
    -- Extensão Zbkx (permutação por tabela) presente.
    constant ISA_ZBKX          : boolean := false;

    -- Extensões comprimidas

    -- Extensão C (instruções comprimidas) presente; exige ISA_ZCA, que a contém.
    constant ISA_C             : boolean := false;
    -- Extensão Zca (instruções comprimidas de inteiros) presente.
    constant ISA_ZCA           : boolean := false;
    -- Extensão Zcb (mais instruções comprimidas) presente; exige ISA_ZCA.
    constant ISA_ZCB           : boolean := false;
    -- Extensão Zcmp (push, pop e movimentos em par) presente; exige ISA_ZCA.
    constant ISA_ZCMP          : boolean := false;
    -- Extensão Zcmt (salto por tabela) presente; exige ISA_ZCA e ISA_ZICSR.
    constant ISA_ZCMT          : boolean := false;
    -- Extensão Zcmop (operações reservadas comprimidas) presente; exige ISA_ZCA.
    constant ISA_ZCMOP         : boolean := false;
    -- Grupo Zce presente; exige ISA_ZCA, ISA_ZCB, ISA_ZCMP e ISA_ZCMT.
    constant ISA_ZCE           : boolean := false;
    -- Extensão Zclsd (carga e escrita de pares comprimidas) presente; exige ISA_ZILSD e ISA_ZCA.
    constant ISA_ZCLSD         : boolean := false;

    -- Extensões de controle e status

    -- Extensão Zicsr e tratamento de exceções do modo máquina presentes.
    constant ISA_ZICSR          : boolean := false;
    -- Interrupções de máquina presentes (mip e mie); exige ISA_ZICSR.
    constant PRIV_M_INTERRUPTS  : boolean := false;
    -- Falhas de acesso (causas 1, 5 e 7) geradas fora do mapa válido; exige ISA_ZICSR.
    constant PRIV_ACCESS_FAULTS : boolean := false;
    -- Extensão Zicntr (mcycle, minstret, time) presente; exige ISA_ZICSR.
    constant ISA_ZICNTR         : boolean := false;
    -- Extensão Zihpm (contadores de eventos) presente; exige ISA_ZICSR.
    constant ISA_ZIHPM          : boolean := false;
    -- Extensão Sscofpmf (estouro de contador de eventos) presente; exige ISA_ZIHPM e PRIV_M_INTERRUPTS.
    constant ISA_SSCOFPMF       : boolean := false;
    -- Modo usuário presente; exige ISA_ZICSR.
    constant ISA_U              : boolean := false;
    -- Extensão Sdext (modo de depuração, com parada e passo a passo) presente; exige ISA_ZICSR.
    constant ISA_SDEXT          : boolean := false;
    -- Extensão Smrnmi (interrupções não mascaráveis retomáveis) presente; exige ISA_ZICSR.
    constant ISA_SMRNMI         : boolean := false;
    -- Extensão Smepmp (PMP que também restringe o modo máquina) presente; exige PMP.
    constant ISA_SMEPMP         : boolean := false;
    -- Extensão Sdtrig (gatilhos de depuração) presente; exige ISA_ZICSR.
    constant ISA_SDTRIG         : boolean := false;

    -- Extensões Hint

    -- Extensão Zihintntl (dicas ntl.*) presente.
    constant ISA_ZIHINTNTL     : boolean := false;
    -- Extensão Zihintpause (dica pause) presente.
    constant ISA_ZIHINTPAUSE   : boolean := false;

    -- Constantes derivadas de dependências entre extensões

    -- Algum contador de hardware presente, Zicntr ou Zihpm.
    constant CAP_COUNTERS    : boolean := ISA_ZICNTR or ISA_ZIHPM;
    -- Zba, Zbb e Zbs presentes, o conjunto da letra B.
    constant CAP_B           : boolean := ISA_ZBA and ISA_ZBB and ISA_ZBS;

    -- Configurações das memórias principais (BOOT, $I, memória de instruções, $D e memória de dados).

    -- Configurações da BOOT_MEMORY (memória de inicialização).

    -- Expoente do tamanho da BOOT_MEMORY, que ocupa os endereços [0, 2**BOOT_MEMORY_BITS).
    constant BOOT_MEMORY_BITS  : natural    := 12;
    -- Base da BOOT_MEMORY em bytes, sempre o endereço 0.
    constant BOOT_MEMORY_BASE  : map_addr_st := to_unsigned(0, ADDR_BITS + 1);
    -- Fim exclusivo da BOOT_MEMORY em bytes, 2**BOOT_MEMORY_BITS.
    constant BOOT_MEMORY_END   : map_addr_st := shift_left(to_unsigned(1, ADDR_BITS + 1), BOOT_MEMORY_BITS);

    -- Configurações da memória de instruções

    -- Largura em bits da janela de tag da cache de instruções, de 26 a 29 (26 = 64 MiB), ou ADDR_BITS se menor.
    constant MEM_L1I_WINDOW_BITS : natural    := 26;
    -- Base da memória de instruções em bytes, logo depois da BOOT_MEMORY.
    constant INSTR_BASE          : map_addr_st := resize(unsigned'(x"00001000"), ADDR_BITS + 1);
    -- Fim exclusivo da memória de instruções em bytes.
    constant INSTR_END           : map_addr_st := resize(unsigned'(x"00008000"), ADDR_BITS + 1);

    -- Configurações da memória de dados

    -- Largura em bits da janela de tag da cache de dados, de 26 a 29 (26 = 64 MiB), ou ADDR_BITS se menor.
    constant MEM_L1D_WINDOW_BITS : natural    := 26;
    -- Base da memória de dados em bytes.
    constant DATA_BASE            : map_addr_st := resize(unsigned'(x"00008000"), ADDR_BITS + 1);
    -- Fim exclusivo da memória de dados em bytes.
    constant DATA_END             : map_addr_st := resize(unsigned'(x"40000000"), ADDR_BITS + 1);

    -- Devolve o nome da ISA configurada, como rv32im_zicclsm, na ordem canônica das extensões.
    function isa_string return string;

    -- Confere as dependências entre as constantes e falha na elaboração quando a configuração é
    -- inválida; devolve sempre verdadeiro.

    function check_config return boolean;

end package config_pkg;

package body config_pkg is

    function isa_string return string is

        -- Texto acumulado, com folga para todas as extensões.
        variable text  : string(1 to 256) := (others => ' ');
        -- Número de caracteres já escritos em text.
        variable count : natural          := 0;

        -- Acrescenta o trecho s ao final do texto.

        procedure add (
            s : in string
        ) is
        begin

            for i in s'range loop

                count       := count + 1;
                text(count) := s(i);

            end loop;

        end procedure add;

        -- Acrescenta o trecho s quando a condição cond é verdadeira.

        procedure add_if (
            cond : in boolean;
            s    : in string
        ) is
        begin

            if cond then
                add(s);
            end if;

        end procedure add_if;

    begin

        add_if(RV64, "rv64");
        add_if(not RV64, "rv32");
        add_if(RVE, "e");
        add_if(not RVE, "i");
        add_if(ISA_M, "m");
        add_if(CAP_B, "b");
        add_if(ISA_ZICCLSM, "_zicclsm");
        add_if(ISA_ZICNTR, "_zicntr");
        add_if(ISA_ZICOND, "_zicond");
        add_if(ISA_ZICSR, "_zicsr");
        add_if(ISA_ZIFENCEI, "_zifencei");
        add_if(ISA_ZIHINTNTL, "_zihintntl");
        add_if(ISA_ZIHINTPAUSE, "_zihintpause");
        add_if(ISA_ZIHPM, "_zihpm");
        add_if(ISA_ZILSD, "_zilsd");
        add_if(ISA_ZIMOP, "_zimop");
        add_if(ISA_ZMMUL and not ISA_M, "_zmmul");
        add_if(ISA_ZCA and not ISA_ZCE, "_zca");
        add_if(ISA_ZCB and not ISA_ZCE, "_zcb");
        add_if(ISA_ZCE, "_zce");
        add_if(ISA_ZCLSD, "_zclsd");
        add_if(ISA_ZCMOP, "_zcmop");
        add_if(ISA_ZCMP and not ISA_ZCE, "_zcmp");
        add_if(ISA_ZCMT and not ISA_ZCE, "_zcmt");
        add_if(ISA_ZBA and not CAP_B, "_zba");
        add_if(ISA_ZBB and not CAP_B, "_zbb");
        add_if(ISA_ZBC, "_zbc");
        add_if(ISA_ZBKB, "_zbkb");
        add_if(ISA_ZBKC and not ISA_ZBC, "_zbkc");
        add_if(ISA_ZBKX, "_zbkx");
        add_if(ISA_ZBS and not CAP_B, "_zbs");
        add_if(ISA_ZTSO, "_ztso");
        add_if(ISA_SSCOFPMF, "_sscofpmf");
        add_if(ISA_SMEPMP, "_smepmp");
        add_if(ISA_SMRNMI, "_smrnmi");
        add_if(ISA_SDEXT, "_sdext");
        add_if(ISA_SDTRIG, "_sdtrig");
        return text(1 to count);

    end function isa_string;

    function check_config return boolean is

        -- Um, na largura de map_addr_st, base das potências de dois do mapa.
        constant ONE       : map_addr_st := to_unsigned(1, ADDR_BITS + 1);
        -- Fim do espaço de endereços físico em bytes, 2**ADDR_BITS.
        constant SPACE_END : map_addr_st := shift_left(ONE, ADDR_BITS);

    begin

        assert not (ISA_ZICNTR or ISA_ZIHPM) or ISA_ZICSR
            report "Zicntr e Zihpm exigem Zicsr"
            severity failure;
        assert not PRIV_M_INTERRUPTS or ISA_ZICSR
            report "Interrupcoes exigem Zicsr"
            severity failure;
        assert not ISA_SSCOFPMF or (ISA_ZIHPM and PRIV_M_INTERRUPTS)
            report "Sscofpmf exige Zihpm e interrupcoes"
            severity failure;
        assert not PRIV_ACCESS_FAULTS or ISA_ZICSR
            report "Falhas de acesso exigem Zicsr"
            severity failure;
        assert not ISA_B or (ISA_ZBA and ISA_ZBB and ISA_ZBS)
            report "B exige Zba, Zbb e Zbs"
            severity failure;
        assert not ISA_ZBC or ISA_ZBKC
            report "Zbc exige Zbkc"
            severity failure;
        assert not (ISA_ZCB or ISA_ZCMP or ISA_ZCMT or ISA_ZCMOP) or ISA_ZCA
            report "Zcb, Zcmp, Zcmt e Zcmop exigem Zca"
            severity failure;
        assert not ISA_ZCMT or ISA_ZICSR
            report "Zcmt exige Zicsr"
            severity failure;
        assert not ISA_ZCE or (ISA_ZCA and ISA_ZCB and ISA_ZCMP and ISA_ZCMT)
            report "Zce exige Zca, Zcb, Zcmp e Zcmt"
            severity failure;
        assert not ISA_U or ISA_ZICSR
            report "Modo U exige Zicsr"
            severity failure;
        assert not ISA_SMRNMI or ISA_ZICSR
            report "Smrnmi exige Zicsr"
            severity failure;
        assert not ISA_SDEXT or ISA_ZICSR
            report "Sdext exige Zicsr"
            severity failure;
        assert not ISA_SDTRIG or ISA_ZICSR
            report "Sdtrig exige Zicsr"
            severity failure;
        assert not ISA_C or ISA_ZCA
            report "C exige Zca"
            severity failure;
        assert not ISA_ZCLSD or (ISA_ZILSD and ISA_ZCA)
            report "Zclsd exige Zilsd e Zca"
            severity failure;
        assert MUL_RADIX = 2 or MUL_RADIX = 4
            report "MUL_RADIX aceita 2, 4"
            severity failure;
        assert MUL_STAGES = 1 or MUL_STAGES = 2 or MUL_STAGES = 3 or MUL_STAGES = 4
            report "MUL_STAGES aceita 1, 2, 3, 4"
            severity failure;
        assert DIV_RADIX = 2 or DIV_RADIX = 4
            report "DIV_RADIX aceita 2, 4"
            severity failure;
        assert PRIV_PMP_ENTRIES = 0 or PRIV_PMP_ENTRIES = 16 or PRIV_PMP_ENTRIES = 64
            report "PRIV_PMP_ENTRIES aceita 0, 16, 64"
            severity failure;
        assert DBG_TRIGGERS <= 8
            report "DBG_TRIGGERS aceita 0, 1, 2, 3, 4, 5, 6, 7, 8"
            severity failure;
        assert DBG_TRACE_RAM_KB = 0 or DBG_TRACE_RAM_KB = 1 or DBG_TRACE_RAM_KB = 2 or DBG_TRACE_RAM_KB = 4
            or DBG_TRACE_RAM_KB = 8 or DBG_TRACE_RAM_KB = 16 or DBG_TRACE_RAM_KB = 32 or DBG_TRACE_RAM_KB = 64
            or DBG_TRACE_RAM_KB = 128 or DBG_TRACE_RAM_KB = 256 or DBG_TRACE_RAM_KB = 512 or DBG_TRACE_RAM_KB = 1024
            report "DBG_TRACE_RAM_KB aceita 0, 1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024"
            severity failure;
        assert DBG_TRACE_RETURN_STACK <= 7
            report "DBG_TRACE_RETURN_STACK aceita 0, 1, 2, 3, 4, 5, 6, 7"
            severity failure;
        assert DBG_TRACE_BPRED_BITS <= 7
            report "DBG_TRACE_BPRED_BITS aceita 0, 1, 2, 3, 4, 5, 6, 7"
            severity failure;
        assert DBG_TRACE_JTC_BITS <= 7
            report "DBG_TRACE_JTC_BITS aceita 0, 1, 2, 3, 4, 5, 6, 7"
            severity failure;
        assert DBG_TRACE_TIME_BITS = 0 or DBG_TRACE_TIME_BITS = 16 or DBG_TRACE_TIME_BITS = 32
            or DBG_TRACE_TIME_BITS = 48
            report "DBG_TRACE_TIME_BITS aceita 0, 16, 32, 48"
            severity failure;
        assert DBG_TRACE_CONTEXT_BITS = 0 or DBG_TRACE_CONTEXT_BITS = 32
            report "DBG_TRACE_CONTEXT_BITS aceita 0, 32"
            severity failure;
        assert DBG_TRACE_PIB_WIDTH = 0 or DBG_TRACE_PIB_WIDTH = 1 or DBG_TRACE_PIB_WIDTH = 2 or DBG_TRACE_PIB_WIDTH = 4
            or DBG_TRACE_PIB_WIDTH = 8 or DBG_TRACE_PIB_WIDTH = 16
            report "DBG_TRACE_PIB_WIDTH aceita 0, 1, 2, 4, 8, 16"
            severity failure;
        assert DBG_TRACE_SINK /= SMEM
            report "DBG_TRACE_SINK ainda nao aceita SMEM"
            severity failure;
        assert PRIV_PMP_ENTRIES = 0 or ISA_ZICSR
            report "PRIV_PMP_ENTRIES diferente de 0 exige ISA_ZICSR"
            severity failure;
        assert MUL_RADIX = 2 or MUL_IMPL = ASIC_ITER or MUL_IMPL = ASIC_TREE
            report "MUL_RADIX 4 exige MUL_IMPL ASIC_ITER ou ASIC_TREE"
            severity failure;
        assert MUL_STAGES = 2 or MUL_IMPL = ASIC_TREE or MUL_IMPL = ASIC_SYNTH
            report "MUL_STAGES diferente de 2 exige MUL_IMPL ASIC_TREE ou ASIC_SYNTH"
            severity failure;
        assert not ISA_ZILSD or not RV64
            report "ISA_ZILSD so existe em RV32"
            severity failure;
        assert not ISA_ZCLSD or not RV64
            report "ISA_ZCLSD so existe em RV32"
            severity failure;
        assert not ISA_SMEPMP or PRIV_PMP_ENTRIES /= 0
            report "ISA_SMEPMP exige PRIV_PMP_ENTRIES maior que 0"
            severity failure;
        assert not DBG_MODULE or ISA_SDEXT
            report "DBG_MODULE exige ISA_SDEXT"
            severity failure;
        assert DBG_JTAG = NONE or DBG_MODULE
            report "DBG_JTAG diferente de NONE exige DBG_MODULE"
            severity failure;
        assert DBG_TRIGGERS = 0 or ISA_SDTRIG
            report "DBG_TRIGGERS diferente de 0 exige ISA_SDTRIG"
            severity failure;
        assert not ISA_SDTRIG or DBG_TRIGGERS /= 0
            report "ISA_SDTRIG exige DBG_TRIGGERS maior que 0"
            severity failure;
        assert DBG_TRACE_FORMAT = ETRACE or DBG_TRACE
            report "DBG_TRACE_FORMAT fora do padrao exige DBG_TRACE"
            severity failure;
        assert DBG_TRACE_SINK = RAM or DBG_TRACE
            report "DBG_TRACE_SINK fora do padrao exige DBG_TRACE"
            severity failure;
        assert DBG_TRACE_RAM_KB = 4 or DBG_TRACE
            report "DBG_TRACE_RAM_KB fora do padrao exige DBG_TRACE"
            severity failure;
        assert DBG_TRACE_RETURN_MODE = NONE or DBG_TRACE
            report "DBG_TRACE_RETURN_MODE fora do padrao exige DBG_TRACE"
            severity failure;
        assert DBG_TRACE_RETURN_STACK = 0 or DBG_TRACE
            report "DBG_TRACE_RETURN_STACK fora do padrao exige DBG_TRACE"
            severity failure;
        assert DBG_TRACE_BPRED_BITS = 0 or DBG_TRACE
            report "DBG_TRACE_BPRED_BITS fora do padrao exige DBG_TRACE"
            severity failure;
        assert DBG_TRACE_JTC_BITS = 0 or DBG_TRACE
            report "DBG_TRACE_JTC_BITS fora do padrao exige DBG_TRACE"
            severity failure;
        assert DBG_TRACE_TIME_BITS = 0 or DBG_TRACE
            report "DBG_TRACE_TIME_BITS fora do padrao exige DBG_TRACE"
            severity failure;
        assert DBG_TRACE_CONTEXT_BITS = 0 or DBG_TRACE
            report "DBG_TRACE_CONTEXT_BITS fora do padrao exige DBG_TRACE"
            severity failure;
        assert not DBG_TRACE_DATA or DBG_TRACE
            report "DBG_TRACE_DATA fora do padrao exige DBG_TRACE"
            severity failure;
        assert DBG_TRACE_PIB_WIDTH = 0 or DBG_TRACE
            report "DBG_TRACE_PIB_WIDTH fora do padrao exige DBG_TRACE"
            severity failure;
        assert DBG_TRACE_NTRACE_MODE = BOTH or DBG_TRACE
            report "DBG_TRACE_NTRACE_MODE fora do padrao exige DBG_TRACE"
            severity failure;
        assert DBG_TRACE_CONNECTOR = NONE or DBG_TRACE
            report "DBG_TRACE_CONNECTOR fora do padrao exige DBG_TRACE"
            severity failure;
        assert not DBG_TRACE or DBG_TRACE_SINK /= RAM or DBG_TRACE_RAM_KB /= 0
            report "DBG_TRACE com destino RAM exige DBG_TRACE_RAM_KB maior que 0"
            severity failure;
        assert DBG_TRACE_RETURN_MODE = NONE or DBG_TRACE_RETURN_STACK /= 0
            report "DBG_TRACE_RETURN_MODE exige DBG_TRACE_RETURN_STACK maior que 0"
            severity failure;
        assert DBG_TRACE_RETURN_STACK = 0 or DBG_TRACE_RETURN_MODE /= NONE
            report "DBG_TRACE_RETURN_STACK diferente de 0 exige DBG_TRACE_RETURN_MODE diferente de NONE"
            severity failure;
        assert (DBG_TRACE_RETURN_STACK /= 6 and DBG_TRACE_RETURN_STACK /= 7) or DBG_TRACE_FORMAT /= NTRACE
            or DBG_TRACE_RETURN_MODE = NONE
            report "NTRACE com retorno implicito aceita DBG_TRACE_RETURN_STACK ate 5"
            severity failure;
        assert DBG_TRACE_BPRED_BITS = 0 or DBG_TRACE_FORMAT = ETRACE
            report "DBG_TRACE_BPRED_BITS diferente de 0 exige DBG_TRACE_FORMAT ETRACE"
            severity failure;
        assert DBG_TRACE_JTC_BITS = 0 or DBG_TRACE_FORMAT = ETRACE
            report "DBG_TRACE_JTC_BITS diferente de 0 exige DBG_TRACE_FORMAT ETRACE"
            severity failure;
        assert not DBG_TRACE_DATA or DBG_TRACE_FORMAT = ETRACE
            report "DBG_TRACE_DATA exige DBG_TRACE_FORMAT ETRACE"
            severity failure;
        assert DBG_TRACE_CONTEXT_BITS = 0 or DBG_TRACE_FORMAT = ETRACE
            report "DBG_TRACE_CONTEXT_BITS diferente de 0 exige DBG_TRACE_FORMAT ETRACE"
            severity failure;
        assert (DBG_TRACE_PIB_WIDTH /= 8 and DBG_TRACE_PIB_WIDTH /= 16) or DBG_TRACE_CONNECTOR = MICTOR38
            report "DBG_TRACE_PIB_WIDTH 8 ou 16 exige DBG_TRACE_CONNECTOR MICTOR38"
            severity failure;
        assert DBG_TRACE_NTRACE_MODE = BOTH or DBG_TRACE_FORMAT = NTRACE
            report "DBG_TRACE_NTRACE_MODE fora do padrao exige DBG_TRACE_FORMAT NTRACE"
            severity failure;
        assert ADDR_BITS <= XLEN
            report "ADDR_BITS maior que XLEN"
            severity failure;
        assert PRIV_PMP_ENTRIES = 0 or ADDR_BITS <= pick(RV64, 56, 34)
            report "ADDR_BITS acima do limite do PMP, 34 bits em RV32 e 56 em RV64"
            severity failure;
        assert (MEM_L1I_WINDOW_BITS >= 26 and MEM_L1I_WINDOW_BITS <= 29)
            or (ADDR_BITS < 26 and MEM_L1I_WINDOW_BITS = ADDR_BITS)
            report "MEM_L1I_WINDOW_BITS aceita 26 a 29, ou ADDR_BITS quando menor que 26"
            severity failure;
        assert (MEM_L1D_WINDOW_BITS >= 26 and MEM_L1D_WINDOW_BITS <= 29)
            or (ADDR_BITS < 26 and MEM_L1D_WINDOW_BITS = ADDR_BITS)
            report "MEM_L1D_WINDOW_BITS aceita 26 a 29, ou ADDR_BITS quando menor que 26"
            severity failure;
        assert BOOT_MEMORY_BITS < ADDR_BITS
            report "BOOT_MEMORY_BITS deve ser menor que ADDR_BITS"
            severity failure;
        assert BOOT_MEMORY_BASE = 0
            report "A BOOT_MEMORY deve comecar no endereco 0"
            severity failure;
        assert BOOT_MEMORY_END <= INSTR_BASE
            report "A memoria de instruções deve comecar depois da BOOT_MEMORY"
            severity failure;
        assert INSTR_BASE < INSTR_END
            report "A memória de instruções deve ter tamanho positivo"
            severity failure;
        assert INSTR_END <= DATA_BASE
            report "A memoria de instruções deve terminar antes da memória de dados"
            severity failure;
        assert DATA_BASE < DATA_END
            report "A memória de dados deve ter tamanho positivo"
            severity failure;
        assert DATA_END <= SPACE_END
            report "A memória de dados deve caber no espaço de endereços fisico"
            severity failure;
        assert not MEM_L1I or MEM_INSTR_ON_BUS
            report "Cache de instruções exige MEM_INSTR_ON_BUS"
            severity failure;
        assert not MEM_L1D or MEM_DATA_ON_BUS
            report "Cache de dados exige MEM_DATA_ON_BUS"
            severity failure;
        return true;

    end function check_config;

end package body config_pkg;
