#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build the MT7921AU (MT7961) I/Q firmware iq_dma_v67 from your own linux-firmware copy.

  mt7961-iq-fw-v67.py [INPUT] [-o OUTPUT]

INPUT is linux-firmware's mediatek/WIFI_RAM_CODE_MT7961_1.bin (plain, .zst or
.xz); without it the script looks in /lib/firmware/mediatek/. It must be the
exact stock build 20260224110949 (sha256 b94217a951518a9c14095765f367bc5dd7698f2dc033941d6f18fc2ebd6a2ab9); anything else is
refused. The result (default ./WIFI_RAM_CODE_MT7961_1.bin) is checked against
sha256 5df0e86a70c84593d1085f2a6c7768768703da4c2d83756a5aabc011ecaed54a before it is written.

The patch adds the I/Q stream code and the transmit player (hooks plus a patch body in the
firmware's code RAM) used by the driver in this repository (driver/), and the version label "iq_dma_v67"
(shown as "WM Firmware Version" in the kernel log and by ethtool -i). Only
the changed bytes (2547 in 8 runs) are in this file.

Install (root), then reload the driver or replug the stick:

  install -m 644 WIFI_RAM_CODE_MT7961_1.bin /lib/firmware/mediatek/

The kernel tries the uncompressed name before .zst/.xz, so the stock file can
stay. If your distribution ships this firmware uncompressed, a linux-firmware
update overwrites the patched file; the driver then refuses to stream (it
checks the running firmware) until you patch again. If the firmware is also
in your initramfs, rebuild it. To go back to stock, delete the patched file.
"""
import argparse
import hashlib
import lzma
import os
import re
import subprocess
import sys

NAME = "iq_dma_v67"
SIZE = 792036
IN_SHA256 = "b94217a951518a9c14095765f367bc5dd7698f2dc033941d6f18fc2ebd6a2ab9"
OUT_SHA256 = "5df0e86a70c84593d1085f2a6c7768768703da4c2d83756a5aabc011ecaed54a"
# Earlier builds of this patch: they are not stock, so they cannot be the input
OLDER = {
    "359d398bc2d84656f630226abbf0cc11d2f93577c7b8b505dad48765e9b40906": "iq_dma_v66",
    "df3c6bcc256458953e64a38858c833a4a794e042c175dcce920850f407aab1f3": "iq_dma_v65",
    "1c740c6fe17d9e3ccc175aaef74e10e5187b2bc404ec49096f8a21f1e9714e4f": "iq_dma_v65",
}
FW_DIR = "/lib/firmware/mediatek"
FW_NAME = "WIFI_RAM_CODE_MT7961_1.bin"
BUILD = "20260224110949"
STOCK_URL = ("https://git.kernel.org/pub/scm/linux/kernel/git/firmware/linux-firmware.git/plain/"
             "mediatek/WIFI_RAM_CODE_MT7961_1.bin?id=ced02591a80209ece29604db57ee87126293a3f0")
# (file offset, new bytes as hex)
RUNS = [
    (0x0017a0, "44000002"),
    (0x00bdc2, "49026405"),
    (0x0476be, "84928006f101490084b4"),
    (0x047866, "865a"),
    (0x057770, "9200920092009200920092009200"),
    (0x057fbc, "460800218420141000241410002644200ffc1420002714100030441024f114100024dd9e3a6fa0bc46702017048380c44e82001880c0c0098401140380c580063a6fa0844a00782046f0096b58f7877c4be03c01146380c53a6fa0844a0078203a6fa08446f0096b58f7877c4a003c003bfffcbc51fffff446f0095c58f786304be03c0146102017042080c4c204041080f2c91c46102017042080c4c204041080c5c905ec0c3bfffc84dd9e84a084808460844084218401ec0c3bfffc8446f0096b58f7877c4a003c00f08146f0096c58f78fbc4be03c01f001d5dd8480b680b681b68246102017b683042080ea8400142080ebdd9e92004640021050420a0088049404b620a8c28420a843a881dd9e3a6f9c3c4450004850608044fe2c467380004650210bffbf3860140a88a08400a829a82aa82ba82ca82d5000802c446700009601fe37a82e440000eda82f4400005014028008460324255000014914028009460002008c011402800a1412800b1422800c1432800d460021091442800e04100286460890201412800f0410001a8005141280103a6f9c04dd9e46154000041080c38a01fe039627dd9e3a6faabcefcc46402109814081210402028180e205c20282045202830422028404120285f081b63f810384611432028c840014020291140202901402028d1402028b1402028a140202894615400014020288046080c24603644504320280500001494c3040db503e7fff4403fffff38240000c064e0300d29e295c003fbc4e0200cd400e0c025432800ffe1ff0834e0300c5400e14064e0300c1040080c34c0340bd5c0300204e0200b99694f2864600210a140080c0fa10140080c1460890200400001a1402028e8400f085c20a46080021f1020400002d9402fe0e140f800515cf8004149f8009f78a800605cf800314af80088125f705148f800b46102017041080d05a100604480000e2b43fc105401e04064e1200dc461540004620210904a080c3041102894005000196278801140102895003000046f0096d58f781584be03c015c0000024e0300ae4600210904400284f0069720c02746080021f2020400002d9402fe169a47fe564020a4064e2300a4f2048a4940210406c20846302109042182908c41142182904630210904218291402104064e2200041411829140003808ff07f004f1019b47882750830001f18340049406f5855484001f8067805c8029c03d800646f0096d58f780cc4be03c0180a9808046100444800640228404f303802446f0096d58f780b44be03c0180c8640000084605400088e9146000c2f00251ce0001ffc64600210915c00288800a48ffff744600210944100f011410028c806880478029800aec343a6faa8446f0096d58f780984a003c00800646f0096d58f780cc4be03c01f50580804c92bfc4f087f004f101402480018847402140088008422178088460f58546f0096d58f780b44be03c01f505f407461004408d018006402284045484001ff303802446f0096d58f780b44be03c0180c848ffffaa461021090400828b8c011400828b800a48ffff24461021090400828a8c011400828a800a48ffff1af78515cf8003b61f04af8008049f8009f70a048f800b47c54000800646f0096d58f781584be03c01c0f944408000f305f2038420800646f0096d58f780cc4be03c018460802046240440800646f0096d58f780b44be03c01640000088cc14610210997a7146e00c20400828d8c011400828d5a6802d446389020462540000441801a44530d40d5070401801a8a0440028006c821041100c35a1802f8b41f463021095200000204518289962788051401828950418900144100c08404140100c1460890200400001a1401828f1411828c48ffff444600210944100f021410028c48ffff3c3a6f9c3c46602017046300d05a6006145a60030a3a6f9c0446f0096b58f789d44a003c003a6f9c0446f0096d58f780984a003c003a6f9c0446f0096d58f781684a003c0046002017041000c05a1001185a10020a5a100420460020178420141000c0dd9e041000c1040000c2b601460020178420141000c04a007820041000c1b421141000c2460020178420141000c04a0078203a6f98bc46f0096d58f786284be03c01460020178420141000c03a6f9884dd9e51fffff8140f800015ef800149ffffc2040f800005ef800151ff8008506000204a00782046280021460020170431002d040000d0c811040100274413c000fe0ec00c44000063d5034e0200080411002d8e014c11bffb8401dd9e92003a6faabcefd4460020178440048000d2049000d304a000d4041000d505c000d6046000d7047000da142000dc142000dd142000de142000df142000e0142000e1142000e2042000d146054585500000364c20415f5c0380024e02015b50047fff5c0002004e0201555004ffe05c000fe14e02014f4224242444008000400008064e03014750257fff44004e1f400008064e03013f5c0e04004e02013bfa0e42048024400080064e030134460000f450000240400004064e03012c4621062450210dd3464000fa4220886940018c098c01f18342002824402200064e23011a9eb15c21000a4e220115920a8c0142241824fe145c002ee14e02010c4628308f04510300f2824052f8095a50030448000110463800108481a01a05e18042f48140007804b67f400010024e03011246f0096d58f785f04be03c014e03010864182002f401f1846448200364000009f20246502017b47f0411030004410302f185144280e104410301f103144280e250410c084e7300e4045280e24252d80814510301b6e3a9d946280010403e1408144100084fc2000445c00004462220004031f0048c48fed7462800108780a8d65051010015c1004015c280011441004846402017143100468461143200d864420002ff1ef4866402004364000008640000086448000251c207d040448808f483f287f38883c0f08180a0449186a0f782b61fb41f467e021052228001f289f2074032a008543181008862a09a9694c20b8480d5034c448088a09a8c819694cafb4c448082f203a9df1421800904218009642800028a5c4e25fffdf408a91a5e310011cb08f3018c61f381403f080641e10c1bf2098ca188454025080641ce0400c2cff2038c0188e240202006cac68ec1cec1f702040f8000641800028a3c4e15fffd46180010a08a04308042fe9f9694c212443186a0d5034c018056a08a044080428c01fea796944e23fff8441186a04c00804ac7064608308ff10514100300460020174618308f042000e150000344142083020400001114008301f006c0056412004364000008f0046408200346002017f101145000dd141000de15e000dfd50284c1460020178420146000dc141000d18422141000d8ec2c3a6faa84dd9e84c2d5f1f702b41f84c4d5a7b6034628308fa81950410c0048ffff2084c5d5e380c5d5e158630008d5b692"),
    (0x058c0c, "be8d41c9"),
    (0x0c15c7, "69715f646d615f763637"),
]


def load(path):
    if path.endswith(".zst"):
        try:
            return subprocess.run(["zstd", "-dc", path], check=True, capture_output=True).stdout
        except FileNotFoundError:
            sys.exit("%s: needs the zstd tool to decompress" % path)
    if path.endswith(".xz"):
        return lzma.open(path).read()
    with open(path, "rb") as f:
        return f.read()


def build(data):
    m = re.search(rb"20\d{12}", data[-64:])
    return m.group().decode() if m else "?"


def find_input():
    found = []
    for ext in ("", ".zst", ".xz"):
        p = os.path.join(FW_DIR, FW_NAME + ext)
        if os.path.exists(p):
            data = load(p)
            if hashlib.sha256(data).hexdigest() == IN_SHA256:
                return p, data
            found.append("  %s: build %s, sha256 %s" % (p, build(data), hashlib.sha256(data).hexdigest()))
    sys.exit("no stock %s (build %s, sha256 %s) in %s%s\n"
             "download it and give it as INPUT:\n  curl -o %s.stock '%s'"
             % (FW_NAME, BUILD, IN_SHA256, FW_DIR,
                ":\n" + "\n".join(found) if found else "", FW_NAME, STOCK_URL))


def main():
    ap = argparse.ArgumentParser(description="Build the %s firmware from the stock linux-firmware file." % NAME)
    ap.add_argument("input", nargs="?", help="stock %s (plain, .zst or .xz); default: search %s" % (FW_NAME, FW_DIR))
    ap.add_argument("-o", "--output", default=FW_NAME, help="where to write the patched firmware (default ./%s)" % FW_NAME)
    ap.add_argument("--force", action="store_true", help="overwrite an existing output file")
    a = ap.parse_args()
    if a.input:
        src, data = a.input, load(a.input)
    else:
        src, data = find_input()
    digest = hashlib.sha256(data).hexdigest()
    if digest == OUT_SHA256:
        sys.exit("%s is already %s" % (src, NAME))
    if digest in OLDER:
        sys.exit("%s is %s, an older build of this patch: give the stock file as INPUT" % (src, OLDER[digest]))
    if digest != IN_SHA256 or len(data) != SIZE:
        sys.exit("%s is not the stock firmware this patch is for:\n  sha256 %s\n  expected %s" % (src, digest, IN_SHA256))
    out = bytearray(data)
    for off, hexbytes in RUNS:
        b = bytes.fromhex(hexbytes)
        out[off:off + len(b)] = b
    if len(out) != SIZE or hashlib.sha256(out).hexdigest() != OUT_SHA256:
        sys.exit("internal error: result does not match %s" % OUT_SHA256)
    if os.path.exists(a.output) and not a.force:
        sys.exit("%s exists (use --force)" % a.output)
    if os.path.abspath(a.output) == os.path.abspath(src):
        sys.exit("refusing to overwrite the input")
    with open(a.output, "wb") as f:
        f.write(out)
    print("%s -> %s (%s, sha256 %s)" % (src, a.output, NAME, OUT_SHA256))
    print("install: sudo install -m 644 %s %s/%s   then reload the driver or replug the stick" % (a.output, FW_DIR, FW_NAME))


if __name__ == "__main__":
    main()
