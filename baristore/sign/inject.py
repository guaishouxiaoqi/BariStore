"""插件注入：给 Mach-O 增加加载命令，并解析 .dylib / .deb 插件。

注入方式和 LCSign 一样：把插件 .dylib 放进应用的 Frameworks 目录，
再给主程序增加一条 LC_LOAD_WEAK_DYLIB 加载命令（@rpath/插件名），
缺 @executable_path/Frameworks 的 LC_RPATH 时一并补上。插件随签名
自动签名（bundle._sign 会签根目录下的 loose Mach-O），不需要改签名器。

加命令只能用 load commands 之后、第一个 section 之前的那段零填充空间：
空间不够时明确报错，不猜测、不搬移后面的数据。
"""

import io
import struct
import tarfile

from . import codesign

LC_LOAD_WEAK_DYLIB = 0x80000018
LC_RPATH = 0x8000001C

_LOAD_CMDS = (0xC, LC_LOAD_WEAK_DYLIB, 0x18 | 0x80000000)   # LC_LOAD_DYLIB 及其弱加载写法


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
    .dylib 确实是 Mach-O。"""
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
    return pairs
