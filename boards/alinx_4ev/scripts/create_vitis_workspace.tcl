# Run from XSCT/Vitis 2025.1 after exporting the ALINX XSA.
# This creates the standalone platform and application component.
set workspace [file normalize [file join [file dirname [info script]] .. sw vitis_workspace]]
set xsa [file normalize [file join [file dirname [info script]] .. xsa qec_alinx_4ev.xsa]]

setws $workspace
platform create -name qec_alinx_4ev_platform \
    -hw $xsa -proc psu_cortexa53_0 -os standalone
platform generate
app create -name qec_hw_test -platform qec_alinx_4ev_platform \
    -domain standalone_psu_cortexa53_0 -template {Empty Application} \
    -proc psu_cortexa53_0
importsources -name qec_hw_test \
    -path [file normalize [file join $workspace qec_hw_test src main.c]]
app config -name qec_hw_test compiler-misc {-std=c11}
puts "VITIS_APP_CREATED $workspace/qec_hw_test"
