disk_tools
in_root root26-apps.qcow2 <<'EOF'
bash $S/apply-apps.sh
# sbm-patch.py's SpringBoard.migrator (re-hashed; its CDHash is in root26-apps.tc), when the step made one,
# after checking the disk still has the binary apps-get copied out (sbm.orig) or already the patch
if [ -f $A/install/work/sbm ]; then
	M=$R/System/Library/DataClassMigrators/SpringBoard.migrator/SpringBoard
	if cmp -s $A/install/work/sbm $M; then
		echo "SpringBoard.migrator: already patched"
	elif cmp -s $A/install/work/sbm.orig $M; then
		cat $A/install/work/sbm > $M		# keeps owner and mode
		cmp $A/install/work/sbm $M
		echo "SpringBoard.migrator: patched (no launch images during DataMigration)"
	else
		echo "SpringBoard.migrator on disk is neither the one sbm-patch.py was given nor its patch; stop"; exit 1
	fi
fi
python3 -I $S/root26-nowatchdog.py $R
python3 -I $S/root26-aod.py $R
EOF
