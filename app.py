"""
╔══════════════════════════════════════════════════════════════╗
║           SYSTEM MONITOR - Professional Edition              ║
║         CPU | RAM | DISK | NETWORK | GPU monitoring          ║
╚══════════════════════════════════════════════════════════════╝

Talab qilinadigan kutubxonalar:
    pip install psutil rich

Ishga tushirish:
    python system_monitor.py

Ixtiyoriy (GUI rejim):
    python system_monitor.py --gui
"""

import psutil
import time
import sys
import subprocess
import platform
import argparse
from datetime import datetime
from collections import deque

# ── Rich kutubxonasini tekshirish ─────────────────────────────────────────────
try:
    from rich.console import Console
    from rich.table import Table
    from rich.layout import Layout
    from rich.panel import Panel
    from rich.progress import BarColumn, Progress, TextColumn
    from rich.live import Live
    from rich.text import Text
    from rich.columns import Columns
    from rich import box
    RICH_AVAILABLE = True
except ImportError:
    RICH_AVAILABLE = False
    print("[!] 'rich' kutubxonasi topilmadi. O'rnatish: pip install rich")
    print("    Oddiy rejimda davom etiladi...\n")


# ══════════════════════════════════════════════════════════════════════════════
#  GPU MONITORING
# ══════════════════════════════════════════════════════════════════════════════

class GPUMonitor:
    """GPU ma'lumotlarini olish (Intel / NVIDIA / AMD)."""

    def __init__(self):
        self.backend = self._detect_backend()

    def _detect_backend(self) -> str:
        """Mavjud GPU backend'ni aniqlash."""
        # 1) NVIDIA — nvidia-smi
        try:
            result = subprocess.run(
                ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=3
            )
            if result.returncode == 0:
                return "nvidia"
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

        # 2) Windows — typeperf (Intel UHD / AMD integrated)
        if platform.system() == "Windows":
            try:
                result = subprocess.run(
                    ["typeperf", r"\GPU Engine(*engtype_3D)\Utilization Percentage", "-sc", "1"],
                    capture_output=True, text=True, timeout=5
                )
                if result.returncode == 0 and "%" not in result.stderr:
                    return "typeperf"
            except (FileNotFoundError, subprocess.TimeoutExpired):
                pass

        # 3) Linux — /sys/class/drm
        if platform.system() == "Linux":
            import os
            if os.path.exists("/sys/class/drm"):
                return "linux_drm"

        return "unavailable"

    # ── NVIDIA ────────────────────────────────────────────────────────────────
    def _get_nvidia(self) -> dict:
        try:
            result = subprocess.run(
                ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=3
            )
            if result.returncode == 0:
                parts = [p.strip() for p in result.stdout.strip().split(",")]
                if len(parts) >= 4:
                    return {
                        "utilization": float(parts[0]),
                        "mem_used_mb": float(parts[1]),
                        "mem_total_mb": float(parts[2]),
                        "temperature": float(parts[3]),
                        "source": "NVIDIA (nvidia-smi)",
                    }
        except Exception:
            pass
        return {}

    # ── Windows typeperf (Intel / AMD integrated) ─────────────────────────────
    def _get_typeperf(self) -> dict:
        try:
            result = subprocess.run(
                ["typeperf", r"\GPU Engine(*engtype_3D)\Utilization Percentage", "-sc", "1"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0:
                lines = result.stdout.strip().splitlines()
                values = []
                for line in lines[1:]:          # 1-qator sarlavha
                    parts = line.split(",")
                    for part in parts[1:]:      # 0-qator vaqt
                        try:
                            val = float(part.strip().strip('"'))
                            if 0 <= val <= 100:
                                values.append(val)
                        except ValueError:
                            pass
                if values:
                    avg_util = sum(values) / len(values)
                    return {
                        "utilization": round(avg_util, 1),
                        "mem_used_mb": None,
                        "mem_total_mb": None,
                        "temperature": None,
                        "source": "Intel/AMD (typeperf)",
                    }
        except Exception:
            pass
        return {}

    # ── Umumiy interfeys ──────────────────────────────────────────────────────
    def get_stats(self) -> dict:
        if self.backend == "nvidia":
            return self._get_nvidia()
        elif self.backend == "typeperf":
            return self._get_typeperf()
        return {"utilization": None, "source": "GPU aniqlanmadi"}


# ══════════════════════════════════════════════════════════════════════════════
#  SYSTEM STATS COLLECTOR
# ══════════════════════════════════════════════════════════════════════════════

class SystemStats:
    """Tizim ma'lumotlarini yig'ish moduli."""

    HISTORY_SIZE = 60   # 60 sekundlik tarix

    def __init__(self):
        self.gpu = GPUMonitor()
        self.cpu_history = deque(maxlen=self.HISTORY_SIZE)
        self.ram_history = deque(maxlen=self.HISTORY_SIZE)
        self._prev_net = psutil.net_io_counters()
        self._prev_time = time.time()

    # ── CPU ───────────────────────────────────────────────────────────────────
    def get_cpu(self) -> dict:
        try:
            percent = psutil.cpu_percent(interval=None)
            freq = psutil.cpu_freq()
            per_core = psutil.cpu_percent(percpu=True)
            self.cpu_history.append(percent)
            return {
                "total": percent,
                "per_core": per_core,
                "freq_mhz": round(freq.current, 0) if freq else None,
                "freq_max_mhz": round(freq.max, 0) if freq else None,
                "cores": psutil.cpu_count(logical=False),
                "threads": psutil.cpu_count(logical=True),
            }
        except Exception as e:
            return {"error": str(e)}

    # ── RAM ───────────────────────────────────────────────────────────────────
    def get_ram(self) -> dict:
        try:
            mem = psutil.virtual_memory()
            swap = psutil.swap_memory()
            self.ram_history.append(mem.percent)
            return {
                "percent": mem.percent,
                "used_gb": round(mem.used / 1e9, 2),
                "total_gb": round(mem.total / 1e9, 2),
                "available_gb": round(mem.available / 1e9, 2),
                "swap_percent": swap.percent,
                "swap_used_gb": round(swap.used / 1e9, 2),
                "swap_total_gb": round(swap.total / 1e9, 2),
            }
        except Exception as e:
            return {"error": str(e)}

    # ── DISK ──────────────────────────────────────────────────────────────────
    def get_disks(self) -> list:
        disks = []
        try:
            for part in psutil.disk_partitions(all=False):
                try:
                    usage = psutil.disk_usage(part.mountpoint)
                    io = psutil.disk_io_counters(perdisk=True)
                    dev_name = part.device.replace("\\", "").replace("/dev/", "")
                    disk_io = io.get(dev_name, None) if io else None
                    disks.append({
                        "device": part.device,
                        "mountpoint": part.mountpoint,
                        "fstype": part.fstype,
                        "percent": usage.percent,
                        "used_gb": round(usage.used / 1e9, 2),
                        "total_gb": round(usage.total / 1e9, 2),
                        "free_gb": round(usage.free / 1e9, 2),
                    })
                except (PermissionError, OSError):
                    pass
        except Exception as e:
            disks.append({"error": str(e)})
        return disks

    # ── NETWORK ───────────────────────────────────────────────────────────────
    def get_network(self) -> dict:
        try:
            now = time.time()
            curr = psutil.net_io_counters()
            elapsed = now - self._prev_time

            dl_speed = (curr.bytes_recv - self._prev_net.bytes_recv) / elapsed
            ul_speed = (curr.bytes_sent - self._prev_net.bytes_sent) / elapsed

            self._prev_net = curr
            self._prev_time = now

            return {
                "download_mbps": round(dl_speed / 1e6, 3),
                "upload_mbps": round(ul_speed / 1e6, 3),
                "total_recv_gb": round(curr.bytes_recv / 1e9, 3),
                "total_sent_gb": round(curr.bytes_sent / 1e9, 3),
                "packets_recv": curr.packets_recv,
                "packets_sent": curr.packets_sent,
            }
        except Exception as e:
            return {"error": str(e)}

    # ── GPU ───────────────────────────────────────────────────────────────────
    def get_gpu(self) -> dict:
        try:
            return self.gpu.get_stats()
        except Exception as e:
            return {"error": str(e)}

    # ── Hammasi birgalikda ─────────────────────────────────────────────────────
    def collect_all(self) -> dict:
        return {
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "cpu": self.get_cpu(),
            "ram": self.get_ram(),
            "disks": self.get_disks(),
            "network": self.get_network(),
            "gpu": self.get_gpu(),
        }


# ══════════════════════════════════════════════════════════════════════════════
#  RICH DISPLAY
# ══════════════════════════════════════════════════════════════════════════════

def _bar(value: float, width: int = 20) -> str:
    """Matnli progress bar yasash."""
    filled = int(value / 100 * width)
    return "█" * filled + "░" * (width - filled)


def _color_pct(value: float) -> str:
    """Foizga qarab rang."""
    if value < 50:
        return "green"
    elif value < 80:
        return "yellow"
    return "red"


def build_rich_display(stats: dict, collector: SystemStats) -> Layout:
    """Rich Layout ob'yektini yaratish."""
    console = Console()
    layout = Layout()

    cpu = stats["cpu"]
    ram = stats["ram"]
    net = stats["network"]
    gpu = stats["gpu"]
    disks = stats["disks"]
    ts = stats["timestamp"]

    # ── CPU paneli ────────────────────────────────────────────────────────────
    cpu_pct = cpu.get("total", 0)
    cpu_color = _color_pct(cpu_pct)

    cpu_lines = Text()
    cpu_lines.append(f"  Umumiy:  ", style="bold white")
    cpu_lines.append(f"[{_bar(cpu_pct)}] ", style=cpu_color)
    cpu_lines.append(f"{cpu_pct:5.1f}%\n", style=f"bold {cpu_color}")

    if cpu.get("freq_mhz"):
        cpu_lines.append(f"  Chastota: {cpu['freq_mhz']:.0f} MHz"
                         f" / max {cpu['freq_max_mhz']:.0f} MHz\n", style="dim white")
    cpu_lines.append(f"  Yadrolar: {cpu.get('cores','?')} fizik | "
                     f"{cpu.get('threads','?')} mantiqiy\n", style="dim white")

    # Yadro bo'yicha
    per_core = cpu.get("per_core", [])
    if per_core:
        cpu_lines.append("\n  Yadrolar:\n", style="bold white")
        for i, c in enumerate(per_core):
            cc = _color_pct(c)
            cpu_lines.append(f"    CPU{i:<2} ", style="white")
            cpu_lines.append(f"[{_bar(c, 12)}] ", style=cc)
            cpu_lines.append(f"{c:5.1f}%\n", style=f"bold {cc}")

    # Mini-grafik (tarix)
    if len(collector.cpu_history) > 1:
        cpu_lines.append("\n  So'nggi 30s trend: ", style="bold white")
        hist = list(collector.cpu_history)[-30:]
        blocks = " ▁▂▃▄▅▆▇█"
        trend = ""
        for v in hist:
            idx = min(int(v / 100 * 8), 8)
            trend += blocks[idx]
        cpu_lines.append(trend + "\n", style="cyan")

    cpu_panel = Panel(cpu_lines, title=f"[bold cyan]🖥  CPU[/bold cyan]",
                      border_style="cyan", padding=(0, 1))

    # ── RAM paneli ────────────────────────────────────────────────────────────
    ram_pct = ram.get("percent", 0)
    ram_color = _color_pct(ram_pct)

    ram_lines = Text()
    ram_lines.append(f"  RAM:   ", style="bold white")
    ram_lines.append(f"[{_bar(ram_pct)}] ", style=ram_color)
    ram_lines.append(f"{ram_pct:5.1f}%\n", style=f"bold {ram_color}")
    ram_lines.append(
        f"  Ishlatildi: {ram.get('used_gb','?')} GB / "
        f"{ram.get('total_gb','?')} GB  "
        f"(bo'sh: {ram.get('available_gb','?')} GB)\n", style="white"
    )

    sp = ram.get("swap_percent", 0)
    swap_color = _color_pct(sp)
    ram_lines.append(f"\n  SWAP:  ", style="bold white")
    ram_lines.append(f"[{_bar(sp)}] ", style=swap_color)
    ram_lines.append(f"{sp:5.1f}%  "
                     f"({ram.get('swap_used_gb','?')} / {ram.get('swap_total_gb','?')} GB)\n",
                     style=f"bold {swap_color}")

    if len(collector.ram_history) > 1:
        ram_lines.append("\n  So'nggi 30s trend: ", style="bold white")
        hist = list(collector.ram_history)[-30:]
        blocks = " ▁▂▃▄▅▆▇█"
        trend = "".join(blocks[min(int(v / 100 * 8), 8)] for v in hist)
        ram_lines.append(trend + "\n", style="magenta")

    ram_panel = Panel(ram_lines, title="[bold magenta]💾  RAM[/bold magenta]",
                      border_style="magenta", padding=(0, 1))

    # ── Disk paneli ───────────────────────────────────────────────────────────
    disk_lines = Text()
    for d in disks:
        if "error" in d:
            disk_lines.append(f"  Xato: {d['error']}\n", style="red")
            continue
        dp = d.get("percent", 0)
        dc = _color_pct(dp)
        disk_lines.append(f"  {d['mountpoint']:<10}", style="bold white")
        disk_lines.append(f"[{_bar(dp, 16)}] ", style=dc)
        disk_lines.append(f"{dp:5.1f}%  ", style=f"bold {dc}")
        disk_lines.append(
            f"{d['used_gb']} / {d['total_gb']} GB  "
            f"(bo'sh: {d['free_gb']} GB)  [{d['fstype']}]\n", style="dim white"
        )

    disk_panel = Panel(disk_lines, title="[bold yellow]💿  DISK[/bold yellow]",
                       border_style="yellow", padding=(0, 1))

    # ── Network paneli ────────────────────────────────────────────────────────
    net_lines = Text()
    dl = net.get("download_mbps", 0)
    ul = net.get("upload_mbps", 0)
    dl_color = "green" if dl < 1 else ("yellow" if dl < 10 else "red")
    ul_color = "green" if ul < 1 else ("yellow" if ul < 10 else "red")

    net_lines.append(f"  ⬇ Yuklab olish : ", style="bold white")
    net_lines.append(f"{dl:.3f} MB/s\n", style=f"bold {dl_color}")
    net_lines.append(f"  ⬆ Yuklash      : ", style="bold white")
    net_lines.append(f"{ul:.3f} MB/s\n", style=f"bold {ul_color}")
    net_lines.append(
        f"\n  Jami qabul   : {net.get('total_recv_gb','?')} GB\n", style="dim white")
    net_lines.append(
        f"  Jami yuborildi: {net.get('total_sent_gb','?')} GB\n", style="dim white")

    net_panel = Panel(net_lines, title="[bold green]🌐  NETWORK[/bold green]",
                      border_style="green", padding=(0, 1))

    # ── GPU paneli ────────────────────────────────────────────────────────────
    gpu_lines = Text()
    gpu_util = gpu.get("utilization")
    gpu_src = gpu.get("source", "noma'lum")

    if gpu_util is not None:
        gc = _color_pct(gpu_util)
        gpu_lines.append(f"  Yuklanish : ", style="bold white")
        gpu_lines.append(f"[{_bar(gpu_util)}] ", style=gc)
        gpu_lines.append(f"{gpu_util:5.1f}%\n", style=f"bold {gc}")
        if gpu.get("mem_used_mb") is not None:
            mp = (gpu["mem_used_mb"] / gpu["mem_total_mb"] * 100
                  if gpu["mem_total_mb"] else 0)
            mc = _color_pct(mp)
            gpu_lines.append(f"  Xotira    : ", style="bold white")
            gpu_lines.append(f"[{_bar(mp)}] ", style=mc)
            gpu_lines.append(
                f"{mp:5.1f}%  ({gpu['mem_used_mb']:.0f} / {gpu['mem_total_mb']:.0f} MB)\n",
                style=f"bold {mc}"
            )
        if gpu.get("temperature") is not None:
            tc = "green" if gpu["temperature"] < 70 else ("yellow" if gpu["temperature"] < 85 else "red")
            gpu_lines.append(f"  Harorat   : ", style="bold white")
            gpu_lines.append(f"{gpu['temperature']:.0f}°C\n", style=f"bold {tc}")
    else:
        gpu_lines.append("  GPU ma'lumoti mavjud emas\n", style="dim")
        if "error" in gpu:
            gpu_lines.append(f"  Xato: {gpu['error']}\n", style="red")

    gpu_lines.append(f"\n  Manba: {gpu_src}\n", style="dim white")
    gpu_panel = Panel(gpu_lines, title="[bold blue]🎮  GPU[/bold blue]",
                      border_style="blue", padding=(0, 1))

    # ── Asosiy layout ─────────────────────────────────────────────────────────
    header = Panel(
        Text(f"  🖥  SYSTEM MONITOR  |  {ts}  |  {platform.node()}  |  "
             f"{platform.system()} {platform.release()}",
             style="bold white", justify="center"),
        style="bold blue", box=box.DOUBLE
    )

    layout.split_column(
        Layout(header, name="header", size=3),
        Layout(name="body"),
        Layout(Panel(Text("  [Q] Chiqish", style="dim"), style="dim"),
               name="footer", size=3),
    )
    layout["body"].split_row(
        Layout(name="left"),
        Layout(name="right"),
    )
    layout["left"].split_column(
        Layout(cpu_panel, name="cpu"),
        Layout(ram_panel, name="ram"),
    )
    layout["right"].split_column(
        Layout(disk_panel, name="disk"),
        Layout(net_panel, name="net"),
        Layout(gpu_panel, name="gpu"),
    )
    return layout


# ══════════════════════════════════════════════════════════════════════════════
#  PLAIN TEXT DISPLAY (rich yo'q bo'lganda)
# ══════════════════════════════════════════════════════════════════════════════

def plain_display(stats: dict):
    """Rangsiz matnli chiqish."""
    sep = "─" * 60
    cpu = stats["cpu"]
    ram = stats["ram"]
    net = stats["network"]
    gpu = stats["gpu"]

    print(f"\n{'═'*60}")
    print(f"  SYSTEM MONITOR  |  {stats['timestamp']}")
    print(f"{'═'*60}")

    # CPU
    print(f"\n[CPU]")
    pct = cpu.get("total", 0)
    bar = _bar(pct)
    print(f"  Umumiy : [{bar}] {pct:.1f}%")
    if cpu.get("freq_mhz"):
        print(f"  Chastota: {cpu['freq_mhz']:.0f} / {cpu['freq_max_mhz']:.0f} MHz")
    for i, c in enumerate(cpu.get("per_core", [])):
        print(f"  CPU{i:<2}  : [{_bar(c, 12)}] {c:.1f}%")

    # RAM
    print(f"\n[RAM]")
    rp = ram.get("percent", 0)
    print(f"  RAM  : [{_bar(rp)}] {rp:.1f}%  "
          f"({ram.get('used_gb','?')} / {ram.get('total_gb','?')} GB)")
    sp = ram.get("swap_percent", 0)
    print(f"  SWAP : [{_bar(sp)}] {sp:.1f}%  "
          f"({ram.get('swap_used_gb','?')} / {ram.get('swap_total_gb','?')} GB)")

    # Disk
    print(f"\n[DISK]")
    for d in stats["disks"]:
        if "error" not in d:
            print(f"  {d['mountpoint']:<8} [{_bar(d['percent'], 16)}] {d['percent']:.1f}%  "
                  f"{d['used_gb']}/{d['total_gb']} GB")

    # Network
    print(f"\n[NETWORK]")
    print(f"  ⬇ {net.get('download_mbps', 0):.3f} MB/s  |  ⬆ {net.get('upload_mbps', 0):.3f} MB/s")
    print(f"  Jami qabul: {net.get('total_recv_gb','?')} GB  |  "
          f"Jami yuborildi: {net.get('total_sent_gb','?')} GB")

    # GPU
    print(f"\n[GPU]  ({gpu.get('source','?')})")
    gu = gpu.get("utilization")
    if gu is not None:
        print(f"  Yuklanish : [{_bar(gu)}] {gu:.1f}%")
        if gpu.get("temperature"):
            print(f"  Harorat   : {gpu['temperature']:.0f}°C")
    else:
        print("  GPU ma'lumoti mavjud emas")

    print(f"\n{sep}")
    print("  Yangilanmoqda... (to'xtatish uchun Ctrl+C)")


# ══════════════════════════════════════════════════════════════════════════════
#  GUI (tkinter)
# ══════════════════════════════════════════════════════════════════════════════

def run_gui():
    """Tkinter asosidagi GUI monitor."""
    try:
        import tkinter as tk
        from tkinter import ttk
        import threading
    except ImportError:
        print("[!] tkinter mavjud emas. Terminal rejimiga o'tilmoqda.")
        run_terminal()
        return

    collector = SystemStats()
    root = tk.Tk()
    root.title("System Monitor")
    root.geometry("820x620")
    root.configure(bg="#1e1e2e")
    root.resizable(True, True)

    FONT_TITLE = ("Consolas", 11, "bold")
    FONT_BODY = ("Consolas", 10)
    BG = "#1e1e2e"
    FG = "#cdd6f4"
    ACCENT = "#89b4fa"
    GREEN = "#a6e3a1"
    YELLOW = "#f9e2af"
    RED = "#f38ba8"
    MAGENTA = "#cba6f7"

    # Canvas grafiklari uchun ma'lumot
    cpu_history = deque([0] * 60, maxlen=60)
    ram_history = deque([0] * 60, maxlen=60)

    # ── Frame yaratish yordamchi ───────────────────────────────────────────────
    def make_section(parent, title, row, col, rowspan=1, colspan=1):
        f = tk.LabelFrame(parent, text=title, bg=BG, fg=ACCENT,
                          font=FONT_TITLE, bd=1, relief="groove",
                          labelanchor="n", padx=8, pady=6)
        f.grid(row=row, column=col, rowspan=rowspan, columnspan=colspan,
               sticky="nsew", padx=4, pady=4)
        return f

    # ── Canvas-grafik ─────────────────────────────────────────────────────────
    def make_chart(parent, color="#89b4fa", height=60):
        canvas = tk.Canvas(parent, bg="#181825", height=height,
                           bd=0, highlightthickness=0)
        canvas.pack(fill="x", padx=2, pady=2)
        return canvas

    def draw_chart(canvas, data, color):
        canvas.delete("all")
        w = canvas.winfo_width() or 200
        h = canvas.winfo_height() or 60
        n = len(data)
        if n < 2:
            return
        step = w / (n - 1)
        points = []
        for i, v in enumerate(data):
            x = i * step
            y = h - (v / 100 * (h - 4)) - 2
            points.extend([x, y])
        if len(points) >= 4:
            canvas.create_line(points, fill=color, width=2, smooth=True)

    # ── Progress bar ──────────────────────────────────────────────────────────
    def color_for(pct):
        if pct < 50: return GREEN
        if pct < 80: return YELLOW
        return RED

    def make_bar(parent, label_text):
        row = tk.Frame(parent, bg=BG)
        row.pack(fill="x", pady=1)
        lbl = tk.Label(row, text=label_text, bg=BG, fg=FG, font=FONT_BODY, width=12, anchor="w")
        lbl.pack(side="left")
        bar = ttk.Progressbar(row, length=200, mode="determinate", maximum=100)
        bar.pack(side="left", padx=4)
        val_lbl = tk.Label(row, text="0%", bg=BG, fg=GREEN, font=FONT_BODY, width=8)
        val_lbl.pack(side="left")
        return bar, val_lbl

    def update_bar(bar, val_lbl, pct):
        bar["value"] = pct
        c = color_for(pct)
        val_lbl.config(text=f"{pct:.1f}%", fg=c)

    # ── Layout ────────────────────────────────────────────────────────────────
    root.columnconfigure(0, weight=1)
    root.columnconfigure(1, weight=1)
    root.rowconfigure(0, weight=2)
    root.rowconfigure(1, weight=2)
    root.rowconfigure(2, weight=1)

    # Header
    hdr = tk.Label(root, text="🖥  SYSTEM MONITOR",
                   bg=BG, fg=ACCENT, font=("Consolas", 14, "bold"))
    hdr.grid(row=0, column=0, columnspan=2, pady=(8, 0))
    time_lbl = tk.Label(root, text="", bg=BG, fg=FG, font=FONT_BODY)
    time_lbl.grid(row=0, column=0, columnspan=2, pady=(30, 0))

    # CPU
    cpu_frame = make_section(root, "🖥  CPU", 1, 0)
    cpu_bar, cpu_val = make_bar(cpu_frame, "Umumiy")
    cpu_freq_lbl = tk.Label(cpu_frame, text="", bg=BG, fg=FG, font=FONT_BODY)
    cpu_freq_lbl.pack(anchor="w")
    cpu_chart = make_chart(cpu_frame, color=ACCENT)

    # RAM
    ram_frame = make_section(root, "💾  RAM", 1, 1)
    ram_bar, ram_val = make_bar(ram_frame, "RAM")
    swap_bar, swap_val = make_bar(ram_frame, "SWAP")
    ram_info_lbl = tk.Label(ram_frame, text="", bg=BG, fg=FG, font=FONT_BODY)
    ram_info_lbl.pack(anchor="w")
    ram_chart = make_chart(ram_frame, color=MAGENTA)

    # Disk
    disk_frame = make_section(root, "💿  DISK", 2, 0)
    disk_text = tk.Text(disk_frame, bg="#181825", fg=FG, font=FONT_BODY,
                        height=4, bd=0, state="disabled")
    disk_text.pack(fill="both", expand=True)

    # Network
    net_frame = make_section(root, "🌐  NETWORK", 2, 1)
    net_dl = tk.Label(net_frame, text="⬇ 0.000 MB/s", bg=BG, fg=GREEN, font=FONT_TITLE)
    net_dl.pack(anchor="w")
    net_ul = tk.Label(net_frame, text="⬆ 0.000 MB/s", bg=BG, fg=YELLOW, font=FONT_TITLE)
    net_ul.pack(anchor="w")
    net_total = tk.Label(net_frame, text="", bg=BG, fg=FG, font=FONT_BODY)
    net_total.pack(anchor="w")

    # GPU
    gpu_frame = make_section(root, "🎮  GPU", 3, 0, colspan=2)
    gpu_bar, gpu_val = make_bar(gpu_frame, "Yuklanish")
    gpu_info_lbl = tk.Label(gpu_frame, text="", bg=BG, fg=FG, font=FONT_BODY)
    gpu_info_lbl.pack(anchor="w")

    # ── Yangilash funksiyasi ──────────────────────────────────────────────────
    def update():
        try:
            stats = collector.collect_all()
            cpu = stats["cpu"]
            ram = stats["ram"]
            net = stats["network"]
            gpu = stats["gpu"]

            time_lbl.config(text=stats["timestamp"])

            # CPU
            cp = cpu.get("total", 0)
            cpu_history.append(cp)
            update_bar(cpu_bar, cpu_val, cp)
            if cpu.get("freq_mhz"):
                cpu_freq_lbl.config(
                    text=f"  {cpu['freq_mhz']:.0f} / {cpu['freq_max_mhz']:.0f} MHz  |  "
                         f"{cpu['cores']} yadro  {cpu['threads']} thread"
                )
            draw_chart(cpu_chart, cpu_history, ACCENT)

            # RAM
            rp = ram.get("percent", 0)
            ram_history.append(rp)
            update_bar(ram_bar, ram_val, rp)
            update_bar(swap_bar, swap_val, ram.get("swap_percent", 0))
            ram_info_lbl.config(
                text=f"  {ram.get('used_gb','?')} / {ram.get('total_gb','?')} GB"
            )
            draw_chart(ram_chart, ram_history, MAGENTA)

            # Disk
            disk_text.config(state="normal")
            disk_text.delete("1.0", "end")
            for d in stats["disks"]:
                if "error" not in d:
                    disk_text.insert("end",
                        f"  {d['mountpoint']:<8} {d['percent']:5.1f}%  "
                        f"{d['used_gb']}/{d['total_gb']} GB  (bo'sh: {d['free_gb']} GB)\n"
                    )
            disk_text.config(state="disabled")

            # Net
            net_dl.config(text=f"⬇ {net.get('download_mbps',0):.3f} MB/s")
            net_ul.config(text=f"⬆ {net.get('upload_mbps',0):.3f} MB/s")
            net_total.config(
                text=f"  Qabul: {net.get('total_recv_gb','?')} GB  |  "
                     f"Yuborildi: {net.get('total_sent_gb','?')} GB"
            )

            # GPU
            gu = gpu.get("utilization")
            if gu is not None:
                update_bar(gpu_bar, gpu_val, gu)
                info = f"  Manba: {gpu.get('source','?')}"
                if gpu.get("temperature"):
                    info += f"  |  Harorat: {gpu['temperature']:.0f}°C"
                if gpu.get("mem_used_mb"):
                    info += (f"  |  VRAM: {gpu['mem_used_mb']:.0f} / "
                             f"{gpu['mem_total_mb']:.0f} MB")
                gpu_info_lbl.config(text=info)
            else:
                gpu_val.config(text="N/A")
                gpu_info_lbl.config(text=f"  {gpu.get('source','GPU aniqlanmadi')}")

        except Exception as e:
            print(f"[GUI xato]: {e}")

        root.after(1000, update)   # 1 sekund keyingisi

    update()
    root.mainloop()


# ══════════════════════════════════════════════════════════════════════════════
#  TERMINAL REJIM
# ══════════════════════════════════════════════════════════════════════════════

def run_terminal():
    """Rich yoki oddiy matnli terminal monitor."""
    collector = SystemStats()

    # CPU percent-ni "priming" qilish (birinchi o'lchov noto'g'ri chiqadi)
    psutil.cpu_percent(interval=0.1)
    time.sleep(10)

    if RICH_AVAILABLE:
        console = Console()
        try:
            with Live(build_rich_display(collector.collect_all(), collector),
                      refresh_per_second=1, screen=True) as live:
                while True:
                    time.sleep(10)
                    stats = collector.collect_all()
                    live.update(build_rich_display(stats, collector))
        except KeyboardInterrupt:
            console.print("\n[bold red]Monitor to'xtatildi.[/bold red]")
    else:
        try:
            while True:
                plain_display(collector.collect_all())
                time.sleep(10)
        except KeyboardInterrupt:
            print("\nMonitor to'xtatildi.")


# ══════════════════════════════════════════════════════════════════════════════
#  MAIN
# ══════════════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="System Monitor – CPU, RAM, Disk, Network, GPU"
    )
    parser.add_argument(
        "--gui", action="store_true",
        help="Tkinter GUI rejimida ishga tushirish"
    )
    args = parser.parse_args()

    if args.gui:
        run_gui()
    else:
        run_terminal()


if __name__ == "__main__":
    main()