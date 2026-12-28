"""插件注入：给 Mach-O 增加加载命令，并解析 .dylib / .deb 插件。

注入方式和 LCSign 一样：把插件 .dylib 放进应用的 Frameworks 目录，
再给主程序增加一条 LC_LOAD_WEAK_DYLIB 加载命令（@rpath/插件名），
缺 @executable_path/Frameworks 的 LC_RPATH 时一并补上。插件随签名
自动签名（bundle._sign 会签根目录下的 loose Mach-O），不需要改签名器。

加命令只能用 load commands 之后、第一个 section 之前的那段零填充空间：
空间不够时明确报错，不猜测、不搬移后面的数据。

插件自身的强依赖（LC_LOAD_DYLIB）如果指向设备上不存在的库（例如越狱
插件 PrisonFLEX 强依赖的 @rpath/CydiaSubstrate.framework/CydiaSubstrate），
dyld 会在启动时直接终止进程——主程序那条弱加载只保护插件本身，
保护不了插件内部的强依赖。这类插件在保存和注入时明确报错，不装进去
再让 App 闪退（1.6.29）。
"""

import io
import struct
import tarfile

from . import codesign

LC_LOAD_WEAK_DYLIB = 0x80000018
LC_RPATH = 0x8000001C
LC_LOAD_DYLIB = 0xC

_LOAD_CMDS = (0xC, LC_LOAD_WEAK_DYLIB, 0x18 | 0x80000000)   # LC_LOAD_DYLIB 及其弱加载写法
# 插件强依赖里这些是运行时必然存在的系统库/框架，其余（@rpath/、/var/jb/ 等）视为缺失。
_SYSTEM_PREFIXES = ("/usr/lib/", "/System/Library/")
# 同批一起注入的库按文件名匹配（含叶子名）算已带；单独的 CydiaSubstrate 名字不放行，
# 因为侧载 App 的 Frameworks 里并没有这个库，dyld 仍会找不到。
_SUBSTRATE_NAMES = {"cydiasubstrate", "ellekit", "libsubstrate", "substrate"}


class InjectError(Exception):
    pass


def _cmd_size(total):
    return (total + 7) & ~7


def _thin_commands(data):
    """Return (ncmds, sizeofcmds, first_section, [(cmd, string_or_None)])."""
    if len(data) < 32 or data[:4] != codesign.THIN:
        raise InjectError("not a little-endian 64-bit Mach-O")
    ncmds, sizeofcmds = struct.unpack_from("<II", data, 16)
    if 32 + sizeofcmds > len(data):
        raise InjectError("Mach-O load commands run past the file")
    first_section, cmds = None, []
    off = 32
    for _ in range(ncmds):
        if off + 8 > 32 + sizeofcmds:
            raise InjectError("truncated load command")
        cmd, size = struct.unpack_from("<II", data, off)
        if size < 8 or off + size > 32 + sizeofcmds:
            raise InjectError("bad load command size")
        text = None
        if cmd in _LOAD_CMDS and size >= 24:
            noff = struct.unpack_from("<I", data, off + 8)[0]
            raw = data[off + noff:off + size]
            text = raw.split(b"\0", 1)[0].decode("utf-8", "replace")
        elif cmd == LC_RPATH and size >= 12:
            noff = struct.unpack_from("<I", data, off + 8)[0]
            raw = data[off + noff:off + size]
            text = raw.split(b"\0", 1)[0].decode("utf-8", "replace")
        cmds.append((cmd, text))
        if cmd == codesign.LC_SEGMENT_64 and size >= 72:
            for i in range(struct.unpack_from("<I", data, off + 64)[0]):
                s = off + 72 + i * 80
                if s + 80 > off + size:
                    break
                o = struct.unpack_from("<I", data, s + 48)[0]
                if o:
                    first_section = o if first_section is None else min(first_section, o)
        off += size
    return ncmds, sizeofcmds, first_section, cmds


def loaded_libraries(data):
    """A thin Mach-O's load commands' paths (for a fat one, its first 64-bit slice's)."""
    return [t for _, t in _thin_commands(_first64(data))[3] if t]


def rpaths(data):
    _, _, _, cmds = _thin_commands(_first64(data))
    return [t for c, t in cmds if c == LC_RPATH and t]


def _first64(data):
    if data[:4] == b"\xca\xfe\xba\xbe":
        slices = codesign.fat_slices(data)
        for _, _, off, size, _ in slices:
            if data[off:off + 4] == codesign.THIN:
                return data[off:off + size]
        raise InjectError("no 64-bit slice in this Mach-O")
    return data


def _dylib_command(path):
    raw = path.encode()
    size = _cmd_size(24 + len(raw) + 1)
    cmd = bytearray(struct.pack("<IIIIII", LC_LOAD_WEAK_DYLIB, size, 24, 0, 0, 0))
    cmd += raw + b"\0"
    cmd += b"\0" * (size - len(cmd))
    return bytes(cmd)


def _rpath_command(path):
    raw = path.encode()
    size = _cmd_size(12 + len(raw) + 1)
    cmd = bytearray(struct.pack("<III", LC_RPATH, size, 12))
    cmd += raw + b"\0"
    cmd += b"\0" * (size - len(cmd))
    return bytes(cmd)


def _add_thin(data, commands):
    """commands: [bytes]. Returns new bytes with them appended after the
    existing load commands, or `data` unchanged when all are already there
    (checked by the caller through `present`)."""
    ncmds, sizeofcmds, first_section, _ = _thin_commands(data)
    at = 32 + sizeofcmds
    blob = b"".join(commands)
    if first_section is None or first_section < at + len(blob) or len(data) < at + len(blob):
        raise InjectError("no room to add a load command to this binary")
    out = bytearray(data)
    out[at:at + len(blob)] = blob
    struct.pack_into("<II", out, 16, ncmds + len(commands), sizeofcmds + len(blob))
    return bytes(out)


def add_load_commands(data, weak_libs=(), rpaths_to_add=()):
    """给 thin 或 fat Mach-O 增加弱加载命令与 LC_RPATH。fat 逐个 64 位
    slice 注入，32 位 slice 跳过；已存在的路径不重复加。"""
    if data[:4] == b"\xca\xfe\xba\xbe":
        out = bytearray(data)
        for _, _, off, size, _ in codesign.fat_slices(data):
            piece = data[off:off + size]
            if piece[:4] != codesign.THIN:
                continue
            done = _add_thin_with(piece, weak_libs, rpaths_to_add)
            if len(done) != size:
                raise InjectError("a fat slice changed size while adding a load command")
            out[off:off + size] = done
        return bytes(out)
    return _add_thin_with(data, weak_libs, rpaths_to_add)


def _add_thin_with(data, weak_libs, rpaths_to_add):
    _, _, _, cmds = _thin_commands(data)
    have_libs = {t for c, t in cmds if c in _LOAD_CMDS and t}
    have_rpaths = {t for c, t in cmds if c == LC_RPATH and t}
    commands = [_dylib_command(p) for p in weak_libs if p not in have_libs]
    commands += [_rpath_command(p) for p in rpaths_to_add if p not in have_rpaths]
    if not commands:
        return data
    return _add_thin(data, commands)


# ---------------------------------------------------------------- 插件文件

def deb_dylibs(data):
    """一个 .deb 里所有 .dylib 的 [(文件名, 字节)]：deb 是 ar 归档，
    里面的 data.tar.gz/.xz/.lzma 解开后取其中的 .dylib（LCSign 的
    DyKit-1.3.0-rootful.deb 就是这种，内含 DyKit.dylib）。"""
    if data[:8] != b"!<arch>\n":
        raise InjectError("not a .deb file")
    members, off = {}, 8
    while off + 60 <= len(data):
        head = data[off:off + 60]
        if head[58:60] != b"`\n":
            break
        name = head[:16].decode("ascii", "replace").strip().rstrip("/")
        try:
            size = int(head[48:58].decode("ascii", "replace").strip() or 0)
        except ValueError:
            break
        members[name] = data[off + 60:off + 60 + size]
        off += 60 + size + (size & 1)
    payload = next((v for k, v in members.items() if k.startswith("data.tar")), None)
    if payload is None:
        raise InjectError("this .deb has no data.tar member")
    found = []
    try:
        with tarfile.open(fileobj=io.BytesIO(payload), mode="r:*") as tar:
            for member in tar.getmembers():
                base = member.name.rsplit("/", 1)[-1]
                if member.isfile() and base.endswith(".dylib"):
                    f = tar.extractfile(member)
                    if f is not None:
                        found.append((base, f.read()))
    except (tarfile.TarError, EOFError, OSError) as e:
        raise InjectError("this .deb cannot be read: %s" % e)
    if not found:
        raise InjectError("no .dylib was found in this .deb")
    return found


def plugin_dylibs(name, data):
    """上传的插件文件（.dylib 或 .deb）解出的 [(文件名, 字节)]，并校验每个
    .dylib 确实是 Mach-O，且没有指向设备上不存在库的强依赖。"""
    lower = name.lower()
    if lower.endswith(".dylib"):
        pairs = [(name.rsplit("/", 1)[-1], data)]
    elif lower.endswith(".deb"):
        pairs = deb_dylibs(data)
    else:
        raise InjectError("only a .dylib or .deb plugin can be added")
    for base, blob in pairs:
        if not codesign.is_macho(blob):
            raise InjectError("%s is not a Mach-O library" % base)
    check_plugin_deps(pairs)
    return pairs


def _strong_deps(data):
    """一个 Mach-O（thin 或 fat 的每个 64 位 slice）里 LC_LOAD_DYLIB 强依赖的路径集合。
    弱加载（LC_LOAD_WEAK_DYLIB）不在内：缺了它 dyld 不会终止进程。"""
    out = set()
    pieces = []
    if data[:4] == b"\xca\xfe\xba\xbe":
        for _, _, off, size, _ in codesign.fat_slices(data):
            piece = data[off:off + size]
            if piece[:4] == codesign.THIN:
                pieces.append(piece)
    elif data[:4] == codesign.THIN:
        pieces.append(data)
    for piece in pieces:
        try:
            _, _, _, cmds = _thin_commands(piece)
        except InjectError:
            continue
        for cmd, text in cmds:
            if cmd == LC_LOAD_DYLIB and text:
                out.add(text)
    return out


def missing_strong_deps(pairs):
    """[(文件名, 字节)] 这批插件里，强依赖了设备上不存在的库的插件名单。
    返回 [(文件名, 缺失的库路径)]。系统库（/usr/lib/、/System/Library/）
    不算缺失；同批一起注入的库按文件名/叶子名匹配上才算已带——单独的
    CydiaSubstrate 名字不放行，因为侧载环境里并没有这个库（PrisonFLEX
    正是因此启动即被 dyld 终止）。其余 @rpath/、/var/jb/ 等路径同样
    视为缺失，在这里拦下。"""
    have = {base.rsplit("/", 1)[-1].casefold() for base, _ in pairs}
    have_stems = {h[:-len(".dylib")] if h.endswith(".dylib") else h for h in have}
    have |= have_stems | _SUBSTRATE_NAMES.intersection(have_stems)
    missing = []
    for base, blob in pairs:
        for dep in sorted(_strong_deps(blob)):
            if dep.startswith(_SYSTEM_PREFIXES):
                continue
            leaf = dep.rsplit("/", 1)[-1].casefold()
            stem = leaf[:-len(".dylib")] if leaf.endswith(".dylib") else leaf
            if leaf in have or stem in have or dep.casefold() in have:
                continue
            missing.append((base, dep))
    return missing


def check_plugin_deps(pairs):
    """这批插件有缺失的强依赖时明确报错（安装页和保存插件时都走这里）。"""
    missing = missing_strong_deps(pairs)
    if missing:
        base, dep = missing[0]
        raise InjectError("%s needs %s, which this device does not have: the app would quit on launch" % (base, dep))
