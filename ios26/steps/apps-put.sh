disk_tools
in_root root26-apps.qcow2 <<'EOF'
bash $S/apply-apps.sh
# sbm-patch.py's SpringBoard.migrator (re-hashed; its CDHash is in root26-apps.tc), when the step made one
if [ -f $A/install/work/sbm ]; then
	cat $A/install/work/sbm > $R/System/Library/DataClassMigrators/SpringBoard.migrator/SpringBoard
	cmp $A/install/work/sbm $R/System/Library/DataClassMigrators/SpringBoard.migrator/SpringBoard
	echo "SpringBoard.migrator: patched (no launch images during DataMigration)"
fi
python3 -I $S/root26-nowatchdog.py $R
python3 -I $S/root26-aod.py $R
EOF
