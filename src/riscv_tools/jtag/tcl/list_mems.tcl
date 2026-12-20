# Lista as instâncias de memória editáveis da placa programada: o índice,
# a profundidade, a largura, o modo de acesso, o tipo e o nome de cada.
#
# Uso: quartus_stp -t list_mems.tcl <hardware> <device>
#
# Imprime uma linha MEM <index> <depth> <width> <mode> <type> <name> por
# instância (o nome é o INSTANCE_NAME do IP, que o editor pode cortar nos
# quatro primeiros caracteres; fica vazio numa instância sem nome) e, por
# último, COUNT=<quantas instâncias há>.

package require ::quartus::insystem_memory_edit

if {[llength $argv] < 2} {
    puts stderr "Usage: quartus_stp -t list_mems.tcl <hardware> <device>"
    exit 1
}
lassign $argv HW DEV

catch { end_memory_edit }
if {[catch { begin_memory_edit -hardware_name $HW -device_name $DEV } err]} {
    puts stderr "begin_memory_edit failed: $err"
    exit 2
}

if {[catch {
    set instances [get_editable_mem_instances -hardware_name $HW -device_name $DEV]
} lerr]} {
    puts stderr "get_editable_mem_instances failed: $lerr"
    catch { end_memory_edit }
    exit 3
}

foreach inst $instances {
    puts "MEM [lindex $inst 0] [lindex $inst 1] [lindex $inst 2] [lindex $inst 3] [lindex $inst 4] [lindex $inst 5]"
}
catch { end_memory_edit }
puts "COUNT=[llength $instances]"
exit 0
