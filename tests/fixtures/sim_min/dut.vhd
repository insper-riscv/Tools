-- ============================================================================
-- DUT mínimo dos testes do simulador
-- ============================================================================
-- Não é um núcleo RV32: só o bastante para provar que a compilação, a simulação
-- e a leitura dos resultados do sim_runner (GHDL e cocotb) funcionam de ponta a
-- ponta. Conta os ciclos de relógio desde o reset e leva o_tohost a 1 quando a
-- contagem chega a cycles.
-- ============================================================================
library ieee;
use ieee.std_logic_1164.all;

entity dut is
    generic (
        -- Ciclos de relógio até o DUT sinalizar o fim
        cycles : integer := 5
    );
    port (
        -- Relógio, ativo na borda de subida
        i_clk    : in  std_logic;
        -- Reset assíncrono, ativo em '1'
        i_rst    : in  std_logic;
        -- Vale 1 depois de cycles ciclos, e 0 antes disso
        o_tohost : out integer
    );
end entity dut;

architecture rtl of dut is
    -- Ciclos contados desde o reset, saturado em cycles
    signal counter : integer := 0;
begin
    assert cycles > 0
        report "cycles deve ser positivo"
        severity failure;

    proc_count : process (i_clk, i_rst)
    begin
        if i_rst = '1' then
            counter <= 0;
        elsif rising_edge(i_clk) then
            if counter < cycles then
                counter <= counter + 1;
            end if;
        end if;
    end process proc_count;

    o_tohost <= 1 when counter >= cycles else 0;
end architecture rtl;
