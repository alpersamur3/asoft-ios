"""Tests of root26-nodm.py on fake roots laid out like the iOS 26 disk after the apps step (the state measured on a
PC install before its DataMigration boot) and like a disk that never booted. Needs root (the script chowns to mobile):
    wsl -d ios-emu -u root -- python3 -I nodm_test.py

The checks (`dm_needed`, `mc_has_migrated`) are written apart from root26-nodm.py, from the disassembly of iOS 26.6.2
23G90: datamigrator runs when LastSystemVersion in com.apple.migration differs from the build or the sentinel
/var/datamigrator/migrate exists (-[DMMigrationState isMigrationNeededWithBuildVersion:...]); MCHasMigrated() is true
when the system and the user MCMeta.plist both hold LastMigratedBuild = the build and the legacy one is absent.
"""
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, '..', 'root26-nodm.py')
BUILD = '23G90'
GROUP_UUID = 'systemgroup.com.apple.configurationprofiles'
NOGROUP = 4294967294
bad = 0


def check(name, cond):
    global bad
    print(('ok   ' if cond else 'FAIL ') + name)
    if not cond:
        bad += 1


def put(path, data, uid=501, gid=501, mode=0o600, fmt=plistlib.FMT_BINARY):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        plistlib.dump(data, f, fmt=fmt)
    os.chown(path, uid, gid)
    os.chmod(path, mode)


def get(path):
    with open(path, 'rb') as f:
        return plistlib.load(f)


def paths(root):
    var = os.path.join(root, 'private/var')
    group = os.path.join(var, 'containers/Shared/SystemGroup', GROUP_UUID)
    return {
        'mig': os.path.join(var, 'mobile/Library/Preferences/com.apple.migration.plist'),
        'group': group,
        'sys': os.path.join(group, 'Library/ConfigurationProfiles/PublicInfo/MCMeta.plist'),
        'user': os.path.join(var, 'mobile/Library/UserConfigurationProfiles/PublicInfo/MCMeta.plist'),
        'legacy': os.path.join(var, 'mobile/Library/ConfigurationProfiles/PublicInfo/MCMeta.plist'),
        'sentinel': os.path.join(var, 'datamigrator/migrate'),
    }


def fake_root(booted=True, sys_build=BUILD, user_build=BUILD):
    root = tempfile.mkdtemp(prefix='nodm-test-')
    os.makedirs(os.path.join(root, 'System/Library/xpc'))
    put(os.path.join(root, 'System/Library/CoreServices/SystemVersion.plist'),
        {'ProductBuildVersion': BUILD, 'ProductVersion': '26.6.2'}, 0, 0, 0o644, plistlib.FMT_XML)
    p = paths(root)
    # as root26-prefs.py + root26-staged.py leave it before the DataMigration boot
    put(p['mig'], {'DMUserDataDisposition': {'SyntheticDidUpgrade': False, 'buildVersion': BUILD},
                   'DMWatchdogPluginsAfterTimeout': False})
    if booted:
        put(os.path.join(p['group'], '.com.apple.mobile_container_manager.metadata.plist'),
            {'MCMMetadataIdentifier': GROUP_UUID, 'MCMMetadataContentClass': 13}, 0, 0, 0o644)
        if sys_build:
            put(p['sys'], {'LastMigratedBuild': sys_build}, 501, NOGROUP, 0o644, plistlib.FMT_XML)
        if user_build:
            put(p['user'], {'LastMigratedBuild': user_build}, 501, 501, 0o644, plistlib.FMT_XML)
    return root


def run(root, *extra):
    r = subprocess.run([sys.executable, '-I', SCRIPT, root] + list(extra), capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def dm_needed(root):
    p = paths(root)
    m = get(p['mig']) if os.path.exists(p['mig']) else {}
    return m.get('LastSystemVersion') != BUILD or os.path.lexists(p['sentinel'])


def mc_has_migrated(root):
    p = paths(root)
    if os.path.exists(p['legacy']):
        return False
    for k in ('sys', 'user'):
        if not os.path.exists(p[k]) or get(p[k]).get('LastMigratedBuild') != BUILD:
            return False
    return True


def is_xml(path):
    with open(path, 'rb') as f:
        return f.read(5) == b'<?xml'


def owner(path):
    st = os.stat(path)
    return st.st_uid, st.st_gid, st.st_mode & 0o7777


def test_after_apps_step():
    root = fake_root()
    try:
        p = paths(root)
        check('before: DataMigration would run', dm_needed(root))
        user_bytes = open(p['user'], 'rb').read()
        rc, out = run(root)
        check('exit 0 (%d)' % rc, rc == 0)
        m = get(p['mig'])
        check('LastSystemVersion = build', m.get('LastSystemVersion') == BUILD)
        check('DMWatchdogPluginsAfterTimeout kept', m.get('DMWatchdogPluginsAfterTimeout') is False)
        check('DMUserDataDisposition kept', m.get('DMUserDataDisposition') == {'SyntheticDidUpgrade': False, 'buildVersion': BUILD})
        check('com.apple.migration mobile 0600', owner(p['mig']) == (501, 501, 0o600))
        check('after: DataMigration would not run', not dm_needed(root))
        s = get(p['sys'])
        check('system MCMeta: LastMigratedBuild and LastMDMMigratedBuild',
              s == {'LastMigratedBuild': BUILD, 'LastMDMMigratedBuild': BUILD})
        check('system MCMeta stays XML', is_xml(p['sys']))
        check('system MCMeta owner/mode kept', owner(p['sys']) == (501, NOGROUP, 0o644))
        check('user MCMeta untouched (already right)', open(p['user'], 'rb').read() == user_bytes)
        check('MCHasMigrated true', mc_has_migrated(root))
        check('no temp file left', not any(f.endswith('.nodm-tmp') for _, _, fs in os.walk(root) for f in fs))
        before = {k: open(p[k], 'rb').read() for k in ('mig', 'sys', 'user')}
        rc, out = run(root)
        check('second run exit 0', rc == 0)
        check('second run changes nothing', all(open(p[k], 'rb').read() == before[k] for k in before))
        check('second run says already', out.count('already') == 3)
    finally:
        shutil.rmtree(root)


def test_old_build_meta():
    root = fake_root(sys_build='23G80', user_build='23G80')
    try:
        p = paths(root)
        check('old build: MCHasMigrated false before', not mc_has_migrated(root))
        rc, out = run(root)
        check('old build: exit 0', rc == 0)
        check('old build: user MCMeta updated', get(p['user']) == {'LastMigratedBuild': BUILD})
        check('old build: user MCMeta owner/mode kept', owner(p['user']) == (501, 501, 0o644))
        check('old build: MCHasMigrated true after', mc_has_migrated(root))
    finally:
        shutil.rmtree(root)


def test_never_booted():
    root = fake_root(booted=False)
    try:
        p = paths(root)
        rc, out = run(root)
        check('never booted: exit 0', rc == 0)
        check('never booted: LastSystemVersion written', get(p['mig']).get('LastSystemVersion') == BUILD)
        check('never booted: no MCMeta made ahead of profiled', not os.path.exists(p['sys']) and not os.path.exists(p['user']))
        check('never booted: says so', 'no system group container yet' in out and 'not there' in out)
    finally:
        shutil.rmtree(root)


def test_no_migration_pref_sentinel_legacy():
    root = fake_root()
    try:
        p = paths(root)
        os.remove(p['mig'])
        os.makedirs(os.path.dirname(p['sentinel']))
        open(p['sentinel'], 'w').close()
        put(p['legacy'], {'LastMigratedBuild': BUILD}, 501, 501, 0o644, plistlib.FMT_XML)
        rc, out = run(root)
        check('missing pref: exit 0', rc == 0)
        m = get(p['mig'])
        check('missing pref: made with LastSystemVersion and DMUserDataDisposition',
              m == {'LastSystemVersion': BUILD, 'DMUserDataDisposition': {'SyntheticDidUpgrade': False, 'buildVersion': BUILD}})
        check('missing pref: mobile 0600', owner(p['mig']) == (501, 501, 0o600))
        check('sentinel removed', not os.path.lexists(p['sentinel']))
        check('legacy MCMeta: warned', 'warning: legacy' in out)
        check('legacy MCMeta: left (profiled migrates it)', os.path.exists(p['legacy']))
    finally:
        shutil.rmtree(root)


def test_bad_args():
    rc, out = run('/nonexistent-root')
    check('not a root: refuses', rc != 0)


if __name__ == '__main__':
    if not hasattr(os, 'geteuid') or os.geteuid() != 0:
        sys.exit('needs root (WSL: wsl -d ios-emu -u root -- python3 -I nodm_test.py)')
    test_after_apps_step()
    test_old_build_meta()
    test_never_booted()
    test_no_migration_pref_sentinel_legacy()
    test_bad_args()
    print('%d failed' % bad)
    sys.exit(1 if bad else 0)
