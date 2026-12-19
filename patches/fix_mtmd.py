import os, shutil, sys
import pefile

root = r"D:\FY\AceTranslatePro_v1.1.0_win64_gpu (1)"
src  = os.path.join(root, "mtmd.dll")
bkdir = r"D:\FY\AceTranslatePro_原始DLL备份"
bk = os.path.join(bkdir, "mtmd.dll.orig")

# 1. backup
os.makedirs(bkdir, exist_ok=True)
if not os.path.exists(bk):
    shutil.copy2(src, bk)
    print("backup ->", bk)
else:
    print("backup exists:", bk)

data = open(src, "rb").read()

# 2. locate the two import names, and confirm they are import-table entries
pe = pefile.PE(src, fast_load=True)
pe.parse_data_directories(
    directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_IMPORT']])
hits = []
for entry in pe.DIRECTORY_ENTRY_IMPORT:
    for imp in entry.imports:
        if not imp.name:
            continue
        n = imp.name.decode()
        if n in ("ggml_flash_attn_ext_set_prec", "ggml_mul_mat_set_prec"):
            hits.append((entry.dll.decode(), n, hex(imp.address)))
pe.close()
for d, n, a in hits:
    print("import entry:", d, "<-", n, "IAT", a)
if len(hits) != 2:
    sys.exit(f"expected 2 import entries, found {len(hits)}")

# 3. patch: shorter name + NUL padding, file length unchanged
NEW = b"ggml_prec_set_acc"
buf = bytearray(data)
patched = []
for old in (b"ggml_flash_attn_ext_set_prec", b"ggml_mul_mat_set_prec"):
    if buf.count(old) != 1:
        sys.exit(f"unexpected occurrence count for {old!r}: {buf.count(old)}")
    if len(NEW) > len(old):
        sys.exit("new name longer than old, cannot patch in place")
    i = buf.find(old)
    buf[i:i + len(old)] = NEW + b"\x00" * (len(old) - len(NEW))
    patched.append((old.decode(), i, len(old)))

assert len(buf) == len(data)
open(src, "wb").write(buf)
for n, off, ln in patched:
    print(f"patched {n} @ 0x{off:x} ({ln} bytes) -> {NEW.decode()}")

# 4. verify: re-parse imports and check every import resolves
pe = pefile.PE(src, fast_load=True)
pe.parse_data_directories(
    directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_IMPORT']])
bad = []
for entry in pe.DIRECTORY_ENTRY_IMPORT:
    target = os.path.join(root, entry.dll.decode())
    if not os.path.exists(target):
        continue
    tp = pefile.PE(target, fast_load=True)
    tp.parse_data_directories(
        directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_EXPORT']])
    ex = {s.name.decode() for s in tp.DIRECTORY_ENTRY_EXPORT.symbols if s.name}
    tp.close()
    for imp in entry.imports:
        if imp.name and imp.name.decode() not in ex:
            bad.append((entry.dll.decode(), imp.name.decode()))
pe.close()
print("remaining unresolved imports:", bad if bad else "none")
