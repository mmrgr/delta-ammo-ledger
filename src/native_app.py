import json
import os
import shutil
import sys
import tempfile
import uuid
from datetime import datetime, timedelta
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk


APP_NAME = "三角洲倒子弹账本"
CYCLE_HOURS = 29 * 24
WARN_HOURS = 27 * 24
LOSS_HOURS = 30 * 24
REMINDER_INTERVAL_MS = 10 * 60 * 1000


def app_folder() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def storage_file() -> Path:
    folder = app_folder()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return folder / "账本数据.json"
    except OSError:
        fallback = Path(os.environ.get("APPDATA", Path.home())) / "DeltaAmmoLedger"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback / "账本数据.json"


DATA_FILE = storage_file()
BACKUP_FILE = DATA_FILE.with_suffix(".json.bak")


def now_text() -> str:
    return datetime.now().replace(minute=0, second=0, microsecond=0).strftime("%Y-%m-%d %H:%M")


def parse_time(value: str) -> datetime:
    value = str(value or "").strip()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            pass
    return datetime.now()


def hours_passed(value: str) -> int:
    return int((datetime.now() - parse_time(value)).total_seconds() // 3600)


class LedgerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_NAME)
        self.geometry("1540x820")
        self.minsize(1280, 700)
        self.configure(bg="#0b1220")
        self.records = self.load_records()
        self.next_reminder_at = 0
        self.build_style()
        self.build_ui()
        self.refresh()
        self.check_cycle(force=True)
        self.after(60_000, self.tick)

    def build_style(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background="#0b1220")
        style.configure("Panel.TFrame", background="#121d2f")
        style.configure("TLabel", background="#121d2f", foreground="#edf4ff", font=("Microsoft YaHei UI", 10))
        style.configure("Muted.TLabel", background="#121d2f", foreground="#91a4c1", font=("Microsoft YaHei UI", 9))
        style.configure("Title.TLabel", background="#0b1220", foreground="#edf4ff", font=("Microsoft YaHei UI", 22, "bold"))
        style.configure("Subtitle.TLabel", background="#0b1220", foreground="#91a4c1", font=("Microsoft YaHei UI", 9))
        style.configure("Clock.TLabel", background="#0b1220", foreground="#62d7ff", font=("Microsoft YaHei UI", 9))
        style.configure("Section.TLabel", background="#121d2f", foreground="#edf4ff", font=("Microsoft YaHei UI", 13, "bold"))
        style.configure("TButton", padding=(10, 7), font=("Microsoft YaHei UI", 9, "bold"))
        style.configure("Primary.TButton", background="#62d7ff", foreground="#06121d")
        style.map("Primary.TButton", background=[("active", "#8de3ff")])
        style.configure("TEntry", fieldbackground="#0d1727", foreground="#edf4ff", insertcolor="#edf4ff")
        style.configure("TCombobox", fieldbackground="#0d1727", background="#0d1727", foreground="#edf4ff", selectbackground="#28526b", selectforeground="#edf4ff", arrowcolor="#62d7ff")
        style.map("TCombobox", fieldbackground=[("readonly", "#0d1727"), ("!disabled", "#0d1727")], background=[("readonly", "#0d1727"), ("!disabled", "#0d1727")], foreground=[("readonly", "#edf4ff"), ("!disabled", "#edf4ff")], selectbackground=[("readonly", "#28526b")], selectforeground=[("readonly", "#edf4ff")])
        style.configure("Treeview", background="#0d1727", fieldbackground="#0d1727", foreground="#edf4ff", rowheight=32, borderwidth=0, font=("Microsoft YaHei UI", 9))
        style.configure("Treeview.Heading", background="#18263d", foreground="#c8d7ed", relief="flat", font=("Microsoft YaHei UI", 9, "bold"))
        style.map("Treeview", background=[("selected", "#28526b")], foreground=[("selected", "#ffffff")])

    def panel(self, parent):
        return ttk.Frame(parent, style="Panel.TFrame", padding=16)

    def build_ui(self):
        header = ttk.Frame(self)
        header.pack(fill="x", padx=22, pady=(18, 12))
        ttk.Label(header, text=APP_NAME, style="Title.TLabel").pack(anchor="w")
        ttk.Label(header, text="独立桌面版 · 不依赖浏览器 · 数据保存为本地账本文件", style="Subtitle.TLabel").pack(anchor="w", pady=(3, 0))
        self.clock = ttk.Label(header, text="", style="Clock.TLabel")
        self.clock.pack(anchor="e")

        root = ttk.Frame(self)
        root.pack(fill="both", expand=True, padx=22, pady=(0, 18))
        root.columnconfigure(1, weight=1)
        root.rowconfigure(0, weight=1)

        form = self.panel(root)
        form.grid(row=0, column=0, sticky="nsw", padx=(0, 16))
        form.columnconfigure(0, weight=1)
        ttk.Label(form, text="新增买入记录", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        self.kind = self.field(form, 1, "品种", "例如：军用电池")
        self.buy_price = self.field(form, 3, "买入单价", "每个物品的买入价")

        ttk.Label(form, text="买入一手数量").grid(row=5, column=0, sticky="w", pady=(12, 4))
        self.qty_mode = tk.StringVar(value="4200")
        self.qty_combo = ttk.Combobox(form, textvariable=self.qty_mode, values=("4200", "1400", "其他"), state="readonly", width=20)
        self.qty_combo.grid(row=6, column=0, sticky="ew")
        self.qty_combo.bind("<<ComboboxSelected>>", self.toggle_custom_qty)
        self.custom_qty = ttk.Entry(form)
        self.custom_qty.insert(0, "")
        self.custom_qty.grid(row=7, column=0, sticky="ew", pady=(6, 0))
        self.custom_qty.grid_remove()

        self.lots = self.field(form, 8, "一次买入几手", "默认 1 手")
        self.lots.insert(0, "1")
        self.target_price = self.field(form, 10, "目标售出单价（可选）", "每个物品的目标售出价")
        self.buy_time = self.field(form, 12, "入账时间（精确到小时）", "YYYY-MM-DD HH:00")
        self.buy_time.insert(0, now_text())
        ttk.Button(form, text="记入账", style="Primary.TButton", command=self.add_record).grid(row=14, column=0, sticky="ew", pady=(16, 0))
        ttk.Label(form, text=f"本地存储：{DATA_FILE}", style="Muted.TLabel", wraplength=320).grid(row=15, column=0, sticky="w", pady=(14, 0))
        ttk.Label(form, text="一次买入多手会合并为一条记录；超过 30 天未结算：损失额 = 买入成本 × 1.1", style="Muted.TLabel", wraplength=320).grid(row=16, column=0, sticky="w", pady=(8, 0))

        ledger = self.panel(root)
        ledger.grid(row=0, column=1, sticky="nsew")
        ledger.rowconfigure(2, weight=1)
        ledger.columnconfigure(0, weight=1)
        ttk.Label(ledger, text="账本", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        actions = ttk.Frame(ledger, style="Panel.TFrame")
        actions.grid(row=0, column=0, sticky="e")
        ttk.Button(actions, text="测试提醒", command=self.demo_reminder).pack(side="left", padx=3)
        ttk.Button(actions, text="卖出结算", command=self.settle_selected).pack(side="left", padx=3)
        ttk.Button(actions, text="撤销结算", command=self.undo_selected).pack(side="left", padx=3)
        ttk.Button(actions, text="删除记录", command=self.delete_selected).pack(side="left", padx=3)
        ttk.Button(actions, text="清空账本", command=self.clear_records).pack(side="left", padx=3)

        self.selected_id = None
        self.table_widths = (230, 130, 150, 145, 95, 120, 220)
        headings = ("品种 / 数量", "买入", "入账时间", "倒计时", "状态", "目标售价", "结算 / 损失")
        table_header = tk.Frame(ledger, bg="#18263d")
        table_header.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        for index, (heading, width) in enumerate(zip(headings, self.table_widths)):
            table_header.grid_columnconfigure(index, minsize=width, weight=1 if index == len(headings) - 1 else 0)
            tk.Label(table_header, text=heading, bg="#18263d", fg="#c8d7ed", anchor="w", padx=8, pady=8, font=("Microsoft YaHei UI", 9, "bold")).grid(row=0, column=index, sticky="ew")

        table_body = tk.Frame(ledger, bg="#0d1727")
        table_body.grid(row=2, column=0, sticky="nsew", pady=(0, 0))
        table_body.grid_rowconfigure(0, weight=1)
        table_body.grid_columnconfigure(0, weight=1)
        self.table_canvas = tk.Canvas(table_body, bg="#0d1727", highlightthickness=0)
        self.table_canvas.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(ledger, orient="vertical", command=self.table_canvas.yview)
        scroll.grid(row=2, column=1, sticky="ns")
        self.table_canvas.configure(yscrollcommand=scroll.set)
        self.rows_frame = tk.Frame(self.table_canvas, bg="#0d1727")
        self.table_window = self.table_canvas.create_window((0, 0), window=self.rows_frame, anchor="nw")
        self.rows_frame.bind("<Configure>", lambda _event: self.table_canvas.configure(scrollregion=self.table_canvas.bbox("all")))
        self.table_canvas.bind("<Configure>", lambda event: self.table_canvas.itemconfigure(self.table_window, width=max(event.width, sum(self.table_widths))))
        self.table_canvas.bind_all("<MouseWheel>", lambda event: self.table_canvas.yview_scroll(-int(event.delta / 120), "units"))

        summary_frame = tk.Frame(ledger, bg="#121d2f")
        summary_frame.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        self.summary_labels = {}
        summary_items = (("open", "待出清"), ("warn", "待提醒"), ("realized", "已实现利润"), ("unrecovered", "未收回成本"), ("losses", "损失金额"), ("actual", "实际利润"))
        for index, (key, title) in enumerate(summary_items):
            summary_frame.columnconfigure(index, weight=1)
            tk.Label(summary_frame, text=title, bg="#121d2f", fg="#91a4c1", font=("Microsoft YaHei UI", 9)).grid(row=0, column=index, sticky="w", padx=(0, 14))
            value = tk.Label(summary_frame, text="0", bg="#121d2f", fg="#edf4ff", font=("Microsoft YaHei UI", 11, "bold"))
            value.grid(row=1, column=index, sticky="w", padx=(0, 14), pady=(3, 0))
            self.summary_labels[key] = value

    def field(self, parent, row, label, placeholder):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=(12, 4))
        entry = ttk.Entry(parent)
        entry.insert(0, "")
        entry.grid(row=row + 1, column=0, sticky="ew")
        entry.bind("<FocusIn>", lambda _e: None)
        return entry

    def toggle_custom_qty(self, _event=None):
        if self.qty_mode.get() == "其他":
            self.custom_qty.grid()
            self.custom_qty.focus_set()
        else:
            self.custom_qty.grid_remove()

    def load_records(self):
        candidates = (DATA_FILE, BACKUP_FILE)
        for path in candidates:
            try:
                if path.exists():
                    data = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(data, list):
                        for record in data:
                            record.setdefault("lots", 1)
                            record.setdefault("lotQty", int(record.get("qty", 0)))
                            if record.get("lossed"):
                                fallback_loss = float(record.get("buyPrice", 0)) * int(record.get("qty", 0)) * 1.1
                                record["lossAmount"] = -abs(float(record.get("lossAmount", fallback_loss)))
                        return data
            except (OSError, json.JSONDecodeError):
                continue
        return []

    def save_records(self):
        DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix="ledger-", suffix=".tmp", dir=DATA_FILE.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self.records, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            if DATA_FILE.exists():
                shutil.copy2(DATA_FILE, BACKUP_FILE)
            os.replace(temp_name, DATA_FILE)
        finally:
            Path(temp_name).unlink(missing_ok=True)

    def add_record(self):
        kind = self.kind.get().strip()
        try:
            buy_price = float(self.buy_price.get())
            lot_qty = int(self.custom_qty.get()) if self.qty_mode.get() == "其他" else int(self.qty_mode.get())
            lots = int(self.lots.get())
            target = self.target_price.get().strip()
            target_price = None if target == "" else float(target)
            buy_time = parse_time(self.buy_time.get()).strftime("%Y-%m-%d %H:%M")
        except ValueError:
            messagebox.showwarning(APP_NAME, "请填写有效的价格、数量和时间。")
            return
        if not kind or buy_price < 0 or lot_qty <= 0 or lots <= 0 or target_price is not None and target_price < 0:
            messagebox.showwarning(APP_NAME, "请检查品种、价格和数量。")
            return
        total_qty = lot_qty * lots
        self.records.insert(0, {"id": str(uuid.uuid4()), "kind": kind, "buyPrice": buy_price, "targetSellPrice": target_price, "lotQty": lot_qty, "lots": lots, "qty": total_qty, "buyDate": buy_time, "settled": False, "lossed": False})
        self.save_records()
        self.reset_form()
        self.refresh()

    def reset_form(self):
        for entry in (self.kind, self.buy_price, self.target_price):
            entry.delete(0, "end")
        self.qty_mode.set("4200")
        self.custom_qty.delete(0, "end")
        self.custom_qty.grid_remove()
        self.lots.delete(0, "end")
        self.lots.insert(0, "1")
        self.buy_time.delete(0, "end")
        self.buy_time.insert(0, now_text())

    def status(self, record):
        if record.get("lossed"):
            return "损失", "loss"
        if record.get("settled"):
            return "已出清", "clear"
        if hours_passed(record.get("buyDate", "")) >= WARN_HOURS:
            return "临近损失", "warn"
        return "持仓中", ""

    def countdown(self, record):
        if record.get("lossed"):
            return "已记为损失"
        elapsed = max(0, min(CYCLE_HOURS, hours_passed(record.get("buyDate", ""))))
        if record.get("settled"):
            return f"已用时 {elapsed // 24}天 {elapsed % 24}时"
        left = max(0, CYCLE_HOURS - hours_passed(record.get("buyDate", "")))
        return f"剩 {left // 24}天 {left % 24}时" if left else "已到期，待处理"

    @staticmethod
    def money(value):
        return f"{float(value):,.2f}"

    def remaining_hours(self, record):
        if record.get("lossed"):
            return 0
        if record.get("settled"):
            return CYCLE_HOURS + 1
        return max(0, CYCLE_HOURS - hours_passed(record.get("buyDate", "")))

    def refresh(self):
        for item in self.rows_frame.winfo_children():
            item.destroy()
        realized = 0.0
        losses = 0.0
        unrecovered = 0.0
        open_count = 0
        warn_count = 0
        ordered_records = sorted(self.records, key=self.remaining_hours)
        for row_index, record in enumerate(ordered_records):
            status, _tag = self.status(record)
            qty = int(record.get("qty", 0))
            lots = int(record.get("lots", 1))
            lot_qty = int(record.get("lotQty", qty // lots if lots else qty))
            buy = float(record.get("buyPrice", 0))
            cost = buy * qty
            target = record.get("targetSellPrice")
            if record.get("settled"):
                realized += float(record.get("profit", 0))
                result = f"净利润 {self.money(record.get('profit', 0))}"
                result_fg = "#ff7184" if float(record.get("profit", 0)) < 0 else "#4fe0a0"
            elif record.get("lossed"):
                losses += float(record.get("lossAmount", 0))
                result = f"损失 {self.money(record.get('lossAmount', 0))}"
                result_fg = "#ff7184"
            else:
                open_count += 1
                unrecovered -= cost
                result = f"未收回 {self.money(-cost)}"
                result_fg = "#ff7184"
            if status == "临近损失":
                warn_count += 1
            urgent = not record.get("settled") and not record.get("lossed") and self.remaining_hours(record) <= 5 * 24
            row_bg = "#4a2531" if urgent else ("#28526b" if record.get("id") == self.selected_id else ("#101b2c" if row_index % 2 else "#0d1727"))
            row = tk.Frame(self.rows_frame, bg=row_bg, highlightthickness=0)
            row.grid(row=row_index, column=0, sticky="ew")
            for index, width in enumerate(self.table_widths):
                row.grid_columnconfigure(index, minsize=width, weight=1 if index == len(self.table_widths) - 1 else 0)
            quantity_text = f"{record.get('kind', '')} / {lot_qty:,}个 × {lots}手 = {qty:,}个" if lots > 1 else f"{record.get('kind', '')} / {qty:,}个"
            values = (quantity_text, f"{self.money(buy)} / 个", record.get("buyDate", ""), self.countdown(record), status, "未设置" if target is None else self.money(target), result)
            for index, (value, width) in enumerate(zip(values, self.table_widths)):
                if index == 4:
                    foreground = "#ff7184" if urgent else ("#ffd166" if status == "临近损失" else "#edf4ff")
                elif index == 6:
                    foreground = "#ff7184" if urgent else result_fg
                else:
                    foreground = "#ff7184" if urgent else "#edf4ff"
                cell = tk.Label(row, text=value, bg=row_bg, fg=foreground, anchor="w", padx=8, pady=8, font=("Microsoft YaHei UI", 9))
                cell.grid(row=0, column=index, sticky="ew")
                cell.bind("<Button-1>", lambda _event, rid=record["id"]: self.select_row(rid))
            row.bind("<Button-1>", lambda _event, rid=record["id"]: self.select_row(rid))
        actual = realized + losses + unrecovered
        self.summary_labels["open"].configure(text=str(open_count), fg="#edf4ff")
        self.summary_labels["warn"].configure(text=str(warn_count), fg="#ffd166" if warn_count else "#edf4ff")
        self.summary_labels["realized"].configure(text=self.money(realized), fg="#ff7184" if realized < 0 else "#4fe0a0")
        self.summary_labels["unrecovered"].configure(text=self.money(unrecovered), fg="#ff7184" if unrecovered < 0 else "#4fe0a0")
        self.summary_labels["losses"].configure(text=self.money(losses), fg="#ff7184" if losses < 0 else "#4fe0a0")
        self.summary_labels["actual"].configure(text=self.money(actual), fg="#ff7184" if actual < 0 else "#4fe0a0")
        self.clock.configure(text=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    def select_row(self, record_id):
        self.selected_id = record_id
        self.refresh()

    def selected_record(self):
        if not self.selected_id:
            messagebox.showinfo(APP_NAME, "请先在账本中选择一条记录。")
            return None
        return next((r for r in self.records if r.get("id") == self.selected_id), None)

    def settle_selected(self):
        record = self.selected_record()
        if not record or record.get("lossed"):
            return
        initial = record.get("targetSellPrice")
        sell = simpledialog.askfloat(APP_NAME, f"请输入“{record.get('kind')}”的卖出单价（每个）：", initialvalue=initial, minvalue=0, parent=self)
        if sell is None:
            return
        revenue = sell * int(record["qty"])
        fee = revenue * 0.16
        record.update({"sellPrice": sell, "fee": fee, "profit": revenue - fee - float(record["buyPrice"]) * int(record["qty"]), "settled": True})
        self.save_records()
        self.refresh()

    def undo_selected(self):
        record = self.selected_record()
        if not record or not record.get("settled"):
            return
        for key in ("sellPrice", "fee", "profit"):
            record.pop(key, None)
        record["settled"] = False
        self.save_records()
        self.refresh()

    def delete_selected(self):
        record = self.selected_record()
        if not record or not messagebox.askyesno(APP_NAME, "确认删除这条记录？", parent=self):
            return
        self.records = [r for r in self.records if r.get("id") != record.get("id")]
        self.selected_id = None
        self.save_records()
        self.refresh()

    def clear_records(self):
        if self.records and messagebox.askyesno(APP_NAME, "确认清空全部账本？", parent=self):
            self.records = []
            self.selected_id = None
            self.save_records()
            self.refresh()

    def mark_expired_losses(self):
        changed = False
        for record in self.records:
            if not record.get("settled") and not record.get("lossed") and hours_passed(record.get("buyDate", "")) >= LOSS_HOURS:
                record["lossed"] = True
                record["lossAmount"] = -float(record.get("buyPrice", 0)) * int(record.get("qty", 0)) * 1.1
                changed = True
        if changed:
            self.save_records()
            self.refresh()
            messagebox.showwarning(APP_NAME, "有记录超过 30 天未结算，已自动记为损失。", parent=self)

    def check_cycle(self, force=False):
        self.mark_expired_losses()
        now = int(datetime.now().timestamp() * 1000)
        if not force and now < self.next_reminder_at:
            return
        due = next((r for r in self.records if not r.get("settled") and not r.get("lossed") and hours_passed(r.get("buyDate", "")) >= WARN_HOURS), None)
        if due:
            self.next_reminder_at = now + REMINDER_INTERVAL_MS
            left = max(0, CYCLE_HOURS - hours_passed(due.get("buyDate", "")))
            messagebox.showwarning(APP_NAME, f"“{due.get('kind')}”这笔 {int(due.get('qty', 0)):,} 个已进入第 27 天提醒区间。\n剩余 {left // 24}天 {left % 24}时。", parent=self)

    def demo_reminder(self):
        demo_time = (datetime.now() - timedelta(hours=WARN_HOURS)).strftime("%Y-%m-%d %H:%M")
        self.records.insert(0, {"id": str(uuid.uuid4()), "kind": "提醒测试记录", "buyPrice": 1, "targetSellPrice": None, "lotQty": 1400, "lots": 1, "qty": 1400, "buyDate": demo_time, "settled": False, "lossed": False})
        self.save_records()
        self.refresh()
        self.next_reminder_at = 0
        self.check_cycle(force=True)

    def tick(self):
        self.refresh()
        self.check_cycle()
        self.after(60_000, self.tick)


if __name__ == "__main__":
    LedgerApp().mainloop()
