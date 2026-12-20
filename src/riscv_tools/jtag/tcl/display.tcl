# Lê ou escreve o registrador de display da plataforma (uma instância Virtual JTAG com um
# registrador de 25 bits, ver seg_display em Memory).
#
# Uso: quartus_stp -t display.tcl <hardware> <device> read
#      quartus_stp -t display.tcl <hardware> <device> write <valor de 24 bits em hex>
#      quartus_stp -t display.tcl <hardware> <device> check <count>
#      quartus_stp -t display.tcl <hardware> <device> fail read|set|clear
#
# Imprime VALUE=<seis dígitos hex>: o registrador como estava quando o scan começou. Depois de
# uma escrita, um segundo scan o relê, então a linha mostra o que o registrador contém agora.
#
# "check" escreve <count> valores pseudoaleatórios, relendo cada um depois que a escrita
# atravessou para o relógio do core, e imprime CHECKED=<count> MISMATCHES=<quantos diferiram>.
package require ::quartus::jtag

if {[llength $argv] < 3} {
    puts stderr "Usage: quartus_stp -t display.tcl <hardware> <device> read|write [<hex value>]"
    exit 1
}
lassign $argv HW DEV MODE
# o display é a terceira instância Virtual JTAG; a porta de depuração da SDRAM e a UART vêm antes
set INSTANCE 2
# dígitos do registrador (4 bits cada, mais o bit de escrita): RV32_DISPLAY_DIGITS, 6 sem a variável
set DIGITS 6
if {[info exists ::env(RV32_DISPLAY_DIGITS)]} {
    set DIGITS $::env(RV32_DISPLAY_DIGITS)
}
set BITS [expr {4 * $DIGITS}]
set MASK [expr {(1 << $BITS) - 1}]

proc fail {code message} {
    puts stderr $message
    catch { device_unlock }
    catch { close_device }
    exit $code
}

proc scan_register {word} {
    global INSTANCE BITS MASK
    set r [device_virtual_dr_shift -instance_index $INSTANCE -length [expr {$BITS + 1}] \
               -dr_value [format %0*x [expr {($BITS + 1 + 3) / 4}] $word] -value_in_hex]
    scan $r %x x
    return [expr {$x & $MASK}]
}

if {[catch {
    open_device -hardware_name $HW -device_name $DEV
    device_lock -timeout 10000
    device_virtual_ir_shift -instance_index $INSTANCE -ir_value 1 -no_captured_ir_value
} err]} {
    fail 2 "cannot open the display: $err"
}

# a flag de falha tem registrador próprio de 2 bits (instrução 2): o bit 0 é o valor, o bit 1 escreve
if {$MODE eq "fail"} {
    if {[llength $argv] < 4} { fail 1 "fail needs read, set or clear" }
    switch -- [lindex $argv 3] {
        read  { set word 0 }
        set   { set word 3 }
        clear { set word 2 }
        default { fail 1 "fail needs read, set or clear" }
    }
    device_virtual_ir_shift -instance_index $INSTANCE -ir_value 2 -no_captured_ir_value
    device_virtual_dr_shift -instance_index $INSTANCE -length 2 -dr_value [format %x $word] -value_in_hex
    # um segundo scan relê o que a flag contém agora
    set r [device_virtual_dr_shift -instance_index $INSTANCE -length 2 -dr_value 0 -value_in_hex]
    scan $r %x x
    puts [format "FLAG=%d" [expr {$x & 1}]]
    catch { device_unlock }
    catch { close_device }
    exit 0
}

if {$MODE eq "check"} {
    if {[llength $argv] < 4} { fail 1 "check needs a count" }
    set count [lindex $argv 3]
    set seed 12345
    set bad 0
    for {set i 0} {$i < $count} {incr i} {
        set seed [expr {($seed * 1103515245 + 12345) & 0x7FFFFFFF}]
        set value [expr {$seed & $MASK}]
        scan_register [expr {(1 << $BITS) | $value}]
        after 2
        if {[scan_register 0] != $value} { incr bad }
    }
    puts "CHECKED=$count MISMATCHES=$bad"
    catch { device_unlock }
    catch { close_device }
    exit 0
}

if {$MODE eq "write"} {
    if {[llength $argv] < 4} { fail 1 "write needs a value" }
    scan [lindex $argv 3] %x value
    if {$value < 0 || $value > $MASK} { fail 1 "the value does not fit in $BITS bits" }
    scan_register [expr {(1 << $BITS) | $value}]
    # a escrita atravessa para o relógio do core: a releitura vem depois que o registrador a recebe
    after 5
}
set v [scan_register 0]
puts [format "VALUE=%0*x" $DIGITS $v]
catch { device_unlock }
catch { close_device }
