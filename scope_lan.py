import argparse
import time
import numpy as np
import pyvisa


def parse_args():
    parser = argparse.ArgumentParser(description="Tektronix MDO34 Delay Measurement")

    parser.add_argument("--ip", default="192.168.1.120", help="Scope IP")
    parser.add_argument("--ch_from", default="CH4", help="From channel (CH1~CH4)")
    parser.add_argument("--ch_to", default="CH3", help="To channel (CH1~CH4)")
    parser.add_argument("--edge1", default="rise", choices=["rise", "fall"])
    parser.add_argument("--edge2", default="rise", choices=["rise", "fall"])
    parser.add_argument("--threshold1", type=float, default=None)
    parser.add_argument("--threshold2", type=float, default=None)

    return parser.parse_args()


class Scope:
    def __init__(self, ip):
        self.rm = pyvisa.ResourceManager()
        self.inst = self.rm.open_resource(f"TCPIP0::{ip}::INSTR")
        self.inst.timeout = 10000
        self.inst.write_termination = "\n"
        self.inst.read_termination = "\n"

    def write(self, cmd):
        self.inst.write(cmd)

    def query(self, cmd):
        return self.inst.query(cmd).strip()

    def close(self):
        self.inst.close()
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
        data = np.array([float(x) for x in raw.split(",")])

        y = (data - yoff) * ymult + yzero
        idx = np.arange(len(y))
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
        raise Exception("找不到 edge")

    i = idx[0]

    t1, t2 = t[i], t[i + 1]
    y1, y2 = y[i], y[i + 1]

    return t1 + (threshold - y1) * (t2 - t1) / (y2 - y1)


def main():
    args = parse_args()

    scope = Scope(args.ip)

    try:
        print("Connected:", scope.query("*IDN?"))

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