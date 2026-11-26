disk_tools
overlay root26-activation.qcow2 root26-apps.qcow2
fresh dsc dscpatch dscpatch-pb dscpatch-lp dscpatch-edge dscpatch-aod
mkdir -p dsc install/work
rm -f install/work/sbm install/work/sbm.orig
in_root root26-apps.qcow2 <<'EOF'
bash $S/apply-staged.sh
C=$R/System/Cryptexes/OS/System/Library/Caches/com.apple.dyld
cp {DSC} $A/dsc/
# SpringBoard.migrator, for sbm-patch.py (no launch images of the system apps during DataMigration)
cp $R/System/Library/DataClassMigrators/SpringBoard.migrator/SpringBoard $A/install/work/sbm.orig
EOF
ls -l dsc install/work/sbm.orig
