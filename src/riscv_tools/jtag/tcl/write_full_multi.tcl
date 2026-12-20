# Grava o conteúdo do MESMO .mif em várias instâncias de memória pelo
# JTAG, tudo dentro de UMA sessão JTAG (um par begin_memory_edit/
# end_memory_edit), em vez de uma sessão por instância. Chamar o
# write_full.tcl N vezes paga N idas e voltas de abrir e fechar sessão
# pelo que é, na prática, uma única escrita lógica. Isso importa num
# projeto que duplica fisicamente uma memória em várias instâncias que
# têm de guardar sempre o mesmo conteúdo (ver na docstring de
# rom_writer.write_rom por que o RV32IM precisa disso: o
# ENABLE_RUNTIME_MOD não aceita uma memória DUAL_PORT verdadeira nesta
# edição do Quartus, então ele usa duas cópias separadas de ROM de porta
# única; cada sessão JTAG tem um custo real, e os testes deste projeto já
# acumulam muito tráfego JTAG por execução).
#
# Uso: quartus_stp -t write_full_multi.tcl <hardware> <device> <mif_path> <instance>...

package require ::quartus::insystem_memory_edit

if {[llength $argv] < 4} {
    puts stderr "Usage: quartus_stp -t write_full_multi.tcl <hardware> <device> <mif_path> <instance>..."
    exit 1
}
set HW [lindex $argv 0]
set DEV [lindex $argv 1]
set MIF_PATH [lindex $argv 2]
set INSTANCES [lrange $argv 3 end]

catch { end_memory_edit }
if {[catch { begin_memory_edit -hardware_name $HW -device_name $DEV } err]} {
    puts stderr "begin_memory_edit failed: $err"
    exit 2
}

foreach INSTANCE $INSTANCES {
    if {[catch {
        update_content_to_memory_from_file -instance_index $INSTANCE \
            -mem_file_path $MIF_PATH -mem_file_type "mif"
    } uerr]} {
        puts stderr "update_content_to_memory_from_file failed for instance $INSTANCE: $uerr"
        catch { end_memory_edit }
        exit 3
    }
    puts "Wrote $MIF_PATH to instance $INSTANCE"
}

catch { end_memory_edit }
exit 0
