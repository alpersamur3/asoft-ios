#!/usr/bin/env python3
"""Write the "migrated" state DataMigration leaves on an iOS 26 Data volume, so the setup can leave
out its DataMigration boot (Install-iOS26.ps1 -NoDataMigration; apply-staged.sh runs this after
root26-staged.py when ASOFT_NODM=1). Run via root26-do.sh on the mounted root ($R = p1, with
p2/Data on $R/private/var):

  root26-do.sh DISK.qcow2 'python3 SCRIPTS/root26-nodm.py $R'

Writes (iOS 26.6.2 23G90; how each was found: notes/handover-2026-11-30/nodm.md):
  com.apple.migration   LastSystemVersion = the image's build. datamigrator runs when it differs from
                        the system version (or /var/datamigrator/migrate exists, removed here);
                        root26-staged.py took it out so DataMigration would run. DMUserDataDisposition
                        as root26-prefs.py writes it, when missing.
  MCMeta.plist (two)    LastMigratedBuild = build in PublicInfo of the configurationprofiles system group
                        container and of mobile's UserConfigurationProfiles: MCHasMigrated()
                        (ManagedConfiguration) is true only when both name the running build and no
                        legacy MCMeta is left; when false, -[MCProfileConnection needsCheckIn] makes an
                        app check in with profiled on every call (the Safari keyboard freeze of the
                        2026-11-04 run without DataMigration). profiled writes both itself at its first
                        start, after its own migration (directories, stubs): they are only set where
                        profiled made its store, never created ahead of it. The system one also gets
                        LastMDMMigratedBuild, as MCMDM.migrator leaves it (read by mdmd).
Left alone, as only DataMigration's own plug-ins read them: mcm_user_migration_status.plist and the
keys of mcm_migration_status.plist (containermanagerd, inside container_perform_data_migration, the
call of ContainerMigrator.migrator), com.apple.springboard.datamigrator (SpringBoard.migrator's
lastBuildVersion), com.apple.migrationpluginwrapper (the plug-ins' own defaults); remotemanagementd's
MigrationStatus.plist is its own start-up migration's record.
Build is read from the image's SystemVersion.plist. Idempotent.
"""
import glob
import os
import plistlib
import sys

MOBILE = 501
CP_GROUP = 'systemgroup.com.apple.configurationprofiles'


def load(path):
    with open(path, 'rb') as f:
        return plistlib.load(f)


def save(path, data, uid, gid, mode, fmt=plistlib.FMT_BINARY):
    tmp = path + '.nodm-tmp'
    with open(tmp, 'wb') as f:
        plistlib.dump(data, f, fmt=fmt)
    os.chown(tmp, uid, gid)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def plist_format(path):
    with open(path, 'rb') as f:
        return plistlib.FMT_BINARY if f.read(6) == b'bplist' else plistlib.FMT_XML


def sysver(root):
    for p in ('System/Library/CoreServices/SystemVersion.plist',
              'System/Library/CoreServices/SystemVersion-iOS.plist'):
        fp = os.path.join(root, p)
        if os.path.exists(fp):
            return load(fp)['ProductBuildVersion']
    sys.exit('no SystemVersion.plist under %s' % root)


def find_container(root, kind, identifier):
    for meta in glob.glob(os.path.join(root, 'private/var/containers', kind, '*',
                                       '.com.apple.mobile_container_manager.metadata.plist')):
        try:
            if load(meta).get('MCMMetadataIdentifier') == identifier:
                return os.path.dirname(meta)
        except Exception:
            pass
    return None


def migration_pref(root, build):
    d = os.path.join(root, 'private/var/mobile/Library/Preferences')
    path = os.path.join(d, 'com.apple.migration.plist')
    data = load(path) if os.path.exists(path) else {}
    was = dict(data)
    data['LastSystemVersion'] = build
    data.setdefault('DMUserDataDisposition', {'SyntheticDidUpgrade': False, 'buildVersion': build})
    if data != was:
        if not os.path.isdir(d):
            os.makedirs(d)
            os.chown(d, MOBILE, MOBILE)
        save(path, data, MOBILE, MOBILE, 0o600)
        print('com.apple.migration: LastSystemVersion %s (was %s)' % (build, was.get('LastSystemVersion')))
    else:
        print('com.apple.migration: LastSystemVersion %s already' % build)
    sentinel = os.path.join(root, 'private/var/datamigrator/migrate')
    if os.path.lexists(sentinel):
        os.remove(sentinel)
        print('removed /var/datamigrator/migrate (it asks for a DataMigration run)')


def mc_meta(root, path, build, mdm):
    """LastMigratedBuild (and LastMDMMigratedBuild) in an MCMeta.plist profiled already made."""
    name = os.path.relpath(path, root)
    if not os.path.exists(path):
        print('%s: not there (profiled has not started on this disk: it writes it after its own migration)' % name)
        return False
    st = os.stat(path)
    fmt = plist_format(path)
    data = load(path)
    want = {'LastMigratedBuild': build}
    if mdm:
        want['LastMDMMigratedBuild'] = build
    if all(data.get(k) == v for k, v in want.items()):
        print('%s: %s already' % (name, ', '.join(sorted(want))))
        return True
    data.update(want)
    save(path, data, st.st_uid, st.st_gid, st.st_mode & 0o7777, fmt)
    print('%s: %s = %s' % (name, ', '.join(sorted(want)), build))
    return True


def legacy_meta(root):
    # MCLegacyMetadataFilePath: with this file present MCHasMigrated() is false whatever the others say
    p = os.path.join(root, 'private/var/mobile/Library/ConfigurationProfiles/PublicInfo/MCMeta.plist')
    if os.path.exists(p):
        print('warning: legacy %s is there: MCHasMigrated() stays false until profiled migrates it'
              % os.path.relpath(p, root))


def main():
    if len(sys.argv) != 2 or not os.path.isdir(os.path.join(sys.argv[1], 'System/Library/xpc')):
        sys.exit(__doc__)
    root = sys.argv[1]
    build = sysver(root)
    print('build', build)
    migration_pref(root, build)
    group = find_container(root, 'Shared/SystemGroup', CP_GROUP)
    if group is None:
        print('%s: no system group container yet (the disk has not booted)' % CP_GROUP)
    else:
        mc_meta(root, os.path.join(group, 'Library/ConfigurationProfiles/PublicInfo/MCMeta.plist'), build, True)
    mc_meta(root, os.path.join(root, 'private/var/mobile/Library/UserConfigurationProfiles/PublicInfo/MCMeta.plist'),
            build, False)
    legacy_meta(root)


if __name__ == '__main__':
    main()
