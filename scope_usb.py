import argparse
import numpy as np
import pyvisa


def parse_args():
    parser = argparse.ArgumentParser(
        description="Tektronix MDO34 Delay Measurement (Auto-detect first Tektronix USB scope)"
    )

    parser.add_argument("--ch_from", default="CH4", help="From channel (CH1~CH4)")
    parser.add_argument("--ch_to", default="CH3", help="To channel (CH1~CH4)")
    parser.add_argument("--edge1", default="rise", choices=["rise", "fall"])
    parser.add_argument("--edge2", default="rise", choices=["rise", "fall"])
    parser.add_argument("--threshold1", type=float, default=None)
    parser.add_argument("--threshold2", type=float, default=None)
    parser.add_argument("--list", action="store_true", help="List all VISA resources and exit")

    return parser.parse_args()


def find_first_tektronix_usb_scope(rm):
    """
    自動搜尋第一台 Tektronix USB 示波器
    條件：
    1. resource 名稱包含 USB
    2. *IDN? 回傳包含 Tektronix
    """
    resources = rm.list_resources()

    usb_resources = [r for r in resources if r.upper().startswith("USB")]
    if not usb_resources:
        raise RuntimeError("找不到任何 USB VISA 裝置")

    for resource in usb_resources:
        inst = None
        try:
            inst = rm.open_resource(resource)
            inst.timeout = 3000
            inst.write_termination = "\n"
            inst.read_termination = "\n"

            idn = inst.query("*IDN?").strip()
            print(f"Found USB device: {resource} -> {idn}")

            if "TEKTRONIX" in idn.upper():
                inst.close()
                return resource, idn

            inst.close()

        except Exception as e:
            print(f"Skip {resource}: {e}")
            if inst is not None:
                try:
                    inst.close()
                except Exception:
                    pass

    raise RuntimeError("有 USB 裝置，但找不到 Tektronix 示波器")


class Scope:
    def __init__(self, resource):
        self.rm = pyvisa.ResourceManager()
        self.inst = self.rm.open_resource(resource)
        self.inst.timeout = 10000
        self.inst.write_termination = "\n"
        self.inst.read_termination = "\n"

    def write(self, cmd):
        self.inst.write(cmd)

    def query(self, cmd):
        return self.inst.query(cmd).strip()

    def close(self):
        try:
            self.inst.close()
        finally:
            self.rm.close()

    def stop(self):
        self.write("ACQUIRE:STATE OFF")

    def get_waveform(self, ch):
        self.stop()

        self.write(f"DATA:SOURCE {ch}")
        self.write("DATA:ENC ASCII")
        self.write("DATA:START 1")
        self.write("DATA:STOP 100000")

        xincr = float(self.query("WFMO:XINCR?"))
        xzero = float(self.query("WFMO:XZERO?"))
        pt_off = float(self.query("WFMO:PT_OFF?"))

        ymult = float(self.query("WFMO:YMULT?"))
        yzero = float(self.query("WFMO:YZERO?"))
        yoff = float(self.query("WFMO:YOFF?"))

        raw = self.query("CURVE?")
        data = np.array([float(x) for x in raw.split(",")], dtype=float)

        y = (data - yoff) * ymult + yzero
        idx = np.arange(len(y), dtype=float)
        t = xzero + (idx - pt_off) * xincr

        return t, y


def find_edge(t, y, direction="rise", threshold=None):
    if threshold is None:
        threshold = (np.min(y) + np.max(y)) / 2

    if direction == "rise":
        cond = (y[:-1] < threshold) & (y[1:] >= threshold)
    else:
        cond = (y[:-1] > threshold) & (y[1:] <= threshold)

    idx = np.where(cond)[0]
    if len(idx) == 0:
        raise Exception(f"找不到 edge，direction={direction}, threshold={threshold:.6f} V")

    i = idx[0]

    t1, t2 = t[i], t[i + 1]
    y1, y2 = y[i], y[i + 1]

    if y2 == y1:
        return t1

    return t1 + (threshold - y1) * (t2 - t1) / (y2 - y1)


def main():
    args = parse_args()

    rm = pyvisa.ResourceManager()

    if args.list:
        resources = rm.list_resources()
        print("Available VISA resources:")
        for r in resources:
            print(" ", r)
        rm.close()
        return

    try:
        resource, idn = find_first_tektronix_usb_scope(rm)
        print("\nAuto-selected Tektronix USB scope:")
        print(" Resource:", resource)
        print(" IDN     :", idn)
    finally:
        rm.close()

    scope = Scope(resource)

    try:
        print("\nConnected:", scope.query("*IDN?"))

        t1, y1 = scope.get_waveform(args.ch_from)
        t2, y2 = scope.get_waveform(args.ch_to)

        tc1 = find_edge(t1, y1, args.edge1, args.threshold1)
        tc2 = find_edge(t2, y2, args.edge2, args.threshold2)

        dt = tc2 - tc1

        print("\n==== RESULT ====")
        print(f"{args.ch_from} edge time: {tc1:.9e} s")
        print(f"{args.ch_to} edge time: {tc2:.9e} s")
        print(f"Delay ({args.ch_to} - {args.ch_from}): {dt:.9e} s")

    finally:
        scope.close()


if __name__ == "__main__":
    main()