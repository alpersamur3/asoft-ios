"""SpringBoard.migrator without the system apps' launch images (iOS 26.6.2 23G90 only).

    sbm-patch.py ORIGINAL PATCHED

On an erase install DataMigration's SpringBoard.migrator finds no recently used apps, so
-[SBDataMigrator performSplashBoardSystemLaunchImagesMigrationRecreating:] has SplashBoard render
the launch images of every system app (42 ASTC images of 1179x2556 through splashboardd and
CARenderServer surfaces) and waits up to 300 s for them. On a guest that is the memory peak of the
DataMigration boot (the plugin's process at 826 MB and +0.84 GiB wired in one minute; K18 notes,
2026-11-26), and none of it is needed: SplashBoard makes a missing launch image when the app first
starts, and the migration's result does not depend on it.

The method's only guard is isEphemeralMultiUser:

    0x337c  bl   objc_msgSend$isEphemeralMultiUser
    0x3380  tbnz w0, #0, 0x3398       ; ephemeral multi-user: skip the call below
    ...
    0x3394  bl   objc_msgSend$performSystemAppMigrationRecreating:
    0x3398  ...                        ; common exit

The patch makes 0x3380 an unconditional b 0x3398, so the method returns as it does on an
ephemeral multi-user device; the plugin's other migrations (icons, posters, Always On Display,
the build version) run as before. Checks the binary's LC_UUID and the instructions around the
patch, and stops on anything else. PATCHED is a copy with that one word changed; the signature
is then re-hashed by reattest.py and its new CDHash goes into the trust cache (tc-like.py).
"""
import struct
import sys

UUID = 'd1a0d6f47a953aceaaa006ef567db6d3'      # /System/Library/DataClassMigrators/SpringBoard.migrator/SpringBoard, 23G90
AT, TARGET = 0x3380, 0x3398                     # tbnz w0, #0, TARGET  ->  b TARGET
TBNZ = 0x37000000 | ((TARGET - AT) // 4) << 5   # 0x370000c0
B = 0x14000000 | (TARGET - AT) // 4             # 0x14000006
CPU_ARM64 = 0x0100000c
LC_SEGMENT_64, LC_UUID = 0x19, 0x1b
KEEP = ' (Install-iOS26.ps1 -KeepMigrationLaunchImages, or ASOFT_KEEP_LAUNCHIMAGES=1, installs without this patch)'


def is_bl(w):
    return w >> 26 == 0x25


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    buf = bytearray(open(sys.argv[1], 'rb').read())
    magic, cpu, _, _, ncmds, _ = struct.unpack_from('<IiiIII', buf)
    if magic != 0xfeedfacf or cpu != CPU_ARM64:
        sys.exit(f'{sys.argv[1]}: not a thin arm64 Mach-O')
    uuid, text = None, None
    off = 32
    for _ in range(ncmds):
        cmd, size = struct.unpack_from('<II', buf, off)
        if cmd == LC_UUID:
            uuid = buf[off + 8:off + 24].hex()
        elif cmd == LC_SEGMENT_64 and buf[off + 8:off + 24].rstrip(b'\0') == b'__TEXT':
            text = struct.unpack_from('<QQQQ', buf, off + 24)     # vmaddr, vmsize, fileoff, filesize
        off += size
    if uuid != UUID:
        sys.exit(f'{sys.argv[1]}: LC_UUID {uuid}, not 23G90\'s SpringBoard.migrator ({UUID}): no patch for it' + KEEP)
    vmaddr, vmsize, fileoff, filesize = text
    if not (vmaddr <= AT and TARGET < vmaddr + min(vmsize, filesize)):
        sys.exit(f'{sys.argv[1]}: 0x{AT:x} is outside __TEXT' + KEEP)
    at = fileoff + AT - vmaddr
    word = lambda a: struct.unpack_from('<I', buf, fileoff + a - vmaddr)[0]
    if word(AT) == B:
        sys.exit(f'{sys.argv[1]}: already patched (b 0x{TARGET:x} at 0x{AT:x}); give the original')
    if word(AT) != TBNZ or not is_bl(word(AT - 4)) or not is_bl(word(TARGET - 4)):
        sys.exit(f'{sys.argv[1]}: unexpected code at 0x{AT - 4:x}..0x{TARGET:x} '
                 f'({word(AT - 4):08x} {word(AT):08x} .. {word(TARGET - 4):08x}): no patch' + KEEP)
    struct.pack_into('<I', buf, at, B)
    open(sys.argv[2], 'wb').write(buf)
    print(f'SpringBoard.migrator {uuid}: 0x{AT:x} tbnz w0,#0,0x{TARGET:x} ({TBNZ:08x}) -> b 0x{TARGET:x} ({B:08x}): '
          f'performSystemAppMigrationRecreating: is skipped (no launch images rendered during DataMigration)')


if __name__ == '__main__':
    main()
