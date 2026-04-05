from __future__ import annotations

import queue
import threading
from datetime import datetime
from tkinter import END, StringVar, messagebox, ttk

import customtkinter as ctk

from models import (
    ProxyRecord,
    VALIDATION_STATUS_INVALID,
    VALIDATION_STATUS_UNCHECKED,
    VALIDATION_STATUS_VALID,
)
from proxy_fetcher import (
    build_country_options,
    fetch_proxies,
    filter_proxies,
    get_source_options,
)
from proxy_validator import validate_proxies


class ProxyCheckerApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Proxy Fetcher & Validator")
        self.geometry("1280x760")
        self.minsize(1100, 680)

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.all_proxies: list[ProxyRecord] = []
        self.filtered_proxies: list[ProxyRecord] = []
        self.queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self.cancel_event = threading.Event()
        self.active_worker: threading.Thread | None = None
        self.sort_column = "address"
        self.sort_descending = False

        self.source_var = StringVar(value=get_source_options()[0])
        self.country_var = StringVar(value="All")
        self.protocol_var = StringVar(value="All")
        self.anonymity_var = StringVar(value="All")
        self.search_var = StringVar()
        self.status_var = StringVar(value="Idle")
        self.summary_var = StringVar(value="Total: 0 | Visible: 0 | Valid: 0 | Invalid: 0 | Unchecked: 0")
        self.progress_var = ctk.DoubleVar(value=0.0)

        self._build_ui()
        self._bind_filter_traces()
        self._schedule_queue_poll()

    def _build_ui(self) -> None:
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # ====== SIDEBAR ======
        sidebar = ctk.CTkFrame(self, width=260, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_rowconfigure(10, weight=1) # Spacer push down

        # App Title
        title_lbl = ctk.CTkLabel(
            sidebar, 
            text="Proxy\nValidator", 
            font=ctk.CTkFont(size=24, weight="bold")
        )
        title_lbl.grid(row=0, column=0, padx=20, pady=(30, 20))

        # --- DATA SOURCE SECTION ---
        fetch_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        fetch_frame.grid(row=1, column=0, padx=20, pady=(0, 20), sticky="ew")
        
        ctk.CTkLabel(fetch_frame, text="Data Source", font=ctk.CTkFont(weight="bold")).pack(anchor="w", pady=(0, 5))
        self.source_combo = ctk.CTkComboBox(fetch_frame, variable=self.source_var, values=get_source_options(), state="readonly")
        self.source_combo.pack(fill="x", pady=(0, 10))
        
        fetch_btn = ctk.CTkButton(fetch_frame, text="Fetch Proxies", command=self.fetch_data, font=ctk.CTkFont(weight="bold"))
        fetch_btn.pack(fill="x")

        # --- FILTERS SECTION ---
        filter_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        filter_frame.grid(row=2, column=0, padx=20, pady=(0, 20), sticky="ew")

        ctk.CTkLabel(filter_frame, text="Filters", font=ctk.CTkFont(weight="bold")).pack(anchor="w", pady=(0, 5))
        
        # Country
        ctk.CTkLabel(filter_frame, text="Country:", font=ctk.CTkFont(size=11)).pack(anchor="w")
        self.country_combo = ctk.CTkComboBox(filter_frame, variable=self.country_var, values=["All"], state="readonly")
        self.country_combo.pack(fill="x", pady=(0, 10))

        # Protocol
        ctk.CTkLabel(filter_frame, text="Protocol:", font=ctk.CTkFont(size=11)).pack(anchor="w")
        self.protocol_combo = ctk.CTkComboBox(filter_frame, variable=self.protocol_var, values=["All", "HTTP", "SOCKS4", "SOCKS5"], state="readonly")
        self.protocol_combo.pack(fill="x", pady=(0, 10))

        # Anonymity
        ctk.CTkLabel(filter_frame, text="Anonymity:", font=ctk.CTkFont(size=11)).pack(anchor="w")
        self.anonymity_combo = ctk.CTkComboBox(filter_frame, variable=self.anonymity_var, values=["All", "Elite", "Anonymous", "Transparent"], state="readonly")
        self.anonymity_combo.pack(fill="x", pady=(0, 15))

        # Search
        self.search_entry = ctk.CTkEntry(filter_frame, textvariable=self.search_var, placeholder_text="Search IP/host/country")
        self.search_entry.pack(fill="x")

        # --- PROGRESS & STATUS (Bottom Sidebar) ---
        status_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        status_frame.grid(row=11, column=0, padx=20, pady=20, sticky="ew")
        
        ctk.CTkLabel(status_frame, textvariable=self.status_var, font=ctk.CTkFont(size=12, slant="italic"), wraplength=220, anchor="w", justify="left").pack(fill="x", pady=(0, 10))
        self.progress_bar = ctk.CTkProgressBar(status_frame, variable=self.progress_var)
        self.progress_bar.pack(fill="x")
        self.progress_bar.set(0)

        # ====== MAIN AREA ======
        main_frame = ctk.CTkFrame(self, fg_color="transparent")
        main_frame.grid(row=0, column=1, sticky="nsew", padx=20, pady=20)
        main_frame.grid_rowconfigure(1, weight=1)
        main_frame.grid_columnconfigure(0, weight=1)

        # Actions Toolbar
        actions_frame = ctk.CTkFrame(main_frame, height=50)
        actions_frame.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        
        # Action Validations
        valid_lbl = ctk.CTkLabel(actions_frame, text="Validate:", font=ctk.CTkFont(weight="bold"))
        valid_lbl.pack(side="left", padx=(16, 4), pady=12)
        ctk.CTkButton(actions_frame, text="Selected", width=100, command=self.validate_selected).pack(side="left", padx=4, pady=12)
        ctk.CTkButton(actions_frame, text="Filtered", width=100, command=self.validate_filtered).pack(side="left", padx=4, pady=12)
        ctk.CTkButton(actions_frame, text="Stop Task", width=80, command=self.stop_tasks, fg_color="#ef4444", hover_color="#dc2626").pack(side="left", padx=(4, 24), pady=12)

        # Action Copies
        copy_lbl = ctk.CTkLabel(actions_frame, text="Copy Output:", font=ctk.CTkFont(weight="bold"))
        copy_lbl.pack(side="left", padx=(12, 4), pady=12)
        ctk.CTkButton(actions_frame, text="Selected", width=90, command=self.copy_selected, fg_color="transparent", border_width=1, text_color=("gray10", "#DCE4EE")).pack(side="left", padx=4, pady=12)
        ctk.CTkButton(actions_frame, text="Filtered", width=90, command=self.copy_filtered, fg_color="transparent", border_width=1, text_color=("gray10", "#DCE4EE")).pack(side="left", padx=4, pady=12)
        ctk.CTkButton(actions_frame, text="Full Info", width=90, command=self.copy_full_info, fg_color="transparent", border_width=1, text_color=("gray10", "#DCE4EE")).pack(side="left", padx=4, pady=12)

        # Table Frame
        table_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        table_frame.grid(row=1, column=0, sticky="nsew")
        table_frame.grid_rowconfigure(0, weight=1)
        table_frame.grid_columnconfigure(0, weight=1)

        columns = ("address", "protocol", "country", "anonymity", "status", "response", "detected_ip", "checked_at")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="extended")
        
        # Enhanced Table Styling
        style = ttk.Style()
        style.theme_use("default")
        
        tree_bg = "#2b2b2b"
        tree_fg = "#e0e0e0"
        header_bg = "#1f1f1f"
        header_fg = "#ffffff"
        selected_bg = "#1f538d"
        
        style.configure(
            "Treeview",
            background=tree_bg,
            foreground=tree_fg,
            fieldbackground=tree_bg,
            rowheight=32,
            borderwidth=0,
            font=("Segoe UI", 10)
        )
        style.configure(
            "Treeview.Heading",
            background=header_bg,
            foreground=header_fg,
            font=("Segoe UI", 10, "bold"),
            borderwidth=0,
            padding=6
        )
        style.map("Treeview", background=[("selected", selected_bg)])
        style.map("Treeview.Heading", background=[('active', '#333333')])

        headings = {
            "address": "Host:Port",
            "protocol": "Protocol",
            "country": "Country",
            "anonymity": "Anonymity",
            "status": "Status",
            "response": "Response (ms)",
            "detected_ip": "Detected IP",
            "checked_at": "Last Checked",
        }
        widths = {
            "address": 180,
            "protocol": 90,
            "country": 90,
            "anonymity": 120,
            "status": 100,
            "response": 110,
            "detected_ip": 140,
            "checked_at": 160,
        }
        for name in columns:
            self.tree.heading(name, text=headings[name], command=lambda column=name: self.sort_by_column(column))
            self.tree.column(name, width=widths[name], anchor="center")

        scrollbar = ctk.CTkScrollbar(table_frame, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns", padx=(4, 0))

        # Bottom Info
        info_frame = ctk.CTkFrame(main_frame, fg_color="transparent", height=30)
        info_frame.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        
        ctk.CTkLabel(info_frame, textvariable=self.summary_var, font=ctk.CTkFont(size=12, weight="bold"), text_color="#a1a1aa").pack(side="left")


    def _bind_filter_traces(self) -> None:
        for variable in (self.country_var, self.protocol_var, self.anonymity_var, self.search_var):
            variable.trace_add("write", self._on_filter_change)

    def _on_filter_change(self, *_args: object) -> None:
        self.apply_filters()

    def _schedule_queue_poll(self) -> None:
        self.after(100, self._process_queue)

    def _process_queue(self) -> None:
        while True:
            try:
                kind, payload = self.queue.get_nowait()
            except queue.Empty:
                break

            if kind == "fetch_success":
                self.all_proxies = payload  # type: ignore[assignment]
                countries = build_country_options(self.all_proxies)
                self.country_combo.configure(values=countries)
                self.country_var.set("All")
                self.apply_filters()
                self.progress_var.set(1.0)
                self.status_var.set(f"Fetched {len(self.all_proxies)} proxies")
            elif kind == "fetch_error":
                self.progress_var.set(0.0)
                self.status_var.set("Fetch failed")
                messagebox.showerror("Fetch failed", str(payload))
            elif kind == "validation_progress":
                completed, total, _record = payload  # type: ignore[misc]
                self.refresh_table()
                self.progress_var.set(completed / total if total else 0.0)
                self.status_var.set(f"Validating... {completed}/{total}")
            elif kind == "validation_done":
                self.refresh_table()
                self.progress_var.set(1.0)
                self.status_var.set(str(payload))
            elif kind == "validation_error":
                self.status_var.set("Validation failed")
                messagebox.showerror("Validation failed", str(payload))

        self._schedule_queue_poll()

    def fetch_data(self) -> None:
        if self._worker_active():
            messagebox.showinfo("Busy", "A background task is already running.")
            return

        source_name = self.source_var.get()
        self.progress_var.set(0.1)
        self.status_var.set(f"Fetching {source_name}...")
        self.cancel_event = threading.Event()

        def run() -> None:
            try:
                proxies = fetch_proxies(source_name)
            except Exception as exc:
                self.queue.put(("fetch_error", exc))
                return
            self.queue.put(("fetch_success", proxies))

        self.active_worker = threading.Thread(target=run, daemon=True)
        self.active_worker.start()

    def apply_filters(self) -> None:
        self.filtered_proxies = filter_proxies(
            self.all_proxies,
            country=self.country_var.get(),
            protocol=self.protocol_var.get(),
            anonymity=self.anonymity_var.get(),
            query=self.search_var.get(),
        )
        self._sort_filtered_proxies()
        self.refresh_table()

    def refresh_table(self) -> None:
        selected_addresses = {self.tree.item(item_id, "values")[0] for item_id in self.tree.selection()}
        self.tree.delete(*self.tree.get_children())

        for record in self.filtered_proxies:
            checked_at = record.last_checked_at.strftime("%Y-%m-%d %H:%M:%S") if record.last_checked_at else ""
            values = (
                record.address,
                record.protocol,
                record.country,
                record.anonymity,
                record.status,
                record.response_time_ms or "",
                record.detected_ip or "",
                checked_at,
            )
            item_id = self.tree.insert("", END, values=values)
            if record.address in selected_addresses:
                self.tree.selection_add(item_id)

        valid_count = sum(1 for record in self.filtered_proxies if record.status == VALIDATION_STATUS_VALID)
        invalid_count = sum(1 for record in self.filtered_proxies if record.status == VALIDATION_STATUS_INVALID)
        unchecked_count = sum(1 for record in self.filtered_proxies if record.status == VALIDATION_STATUS_UNCHECKED)
        self.summary_var.set(
            f"Total: {len(self.all_proxies)} | Visible: {len(self.filtered_proxies)} | "
            f"Valid: {valid_count} | Invalid: {invalid_count} | Unchecked: {unchecked_count}"
        )

    def sort_by_column(self, column: str) -> None:
        if self.sort_column == column:
            self.sort_descending = not self.sort_descending
        else:
            self.sort_column = column
            self.sort_descending = False
        self._sort_filtered_proxies()
        self.refresh_table()

    def _sort_filtered_proxies(self) -> None:
        if not self.filtered_proxies:
            return
        self.filtered_proxies.sort(
            key=lambda record: self._sort_key(record, self.sort_column),
            reverse=self.sort_descending,
        )

    def _sort_key(self, record: ProxyRecord, column: str) -> tuple[int, object]:
        if column == "address":
            return (0, self._address_sort_key(record))
        if column == "protocol":
            return (0, record.protocol)
        if column == "country":
            return (0, record.country)
        if column == "anonymity":
            return (0, record.anonymity)
        if column == "status":
            status_order = {
                VALIDATION_STATUS_VALID: 0,
                VALIDATION_STATUS_INVALID: 1,
                VALIDATION_STATUS_UNCHECKED: 2,
            }
            return (0, status_order.get(record.status, 99))
        if column == "response":
            if record.response_time_ms is None:
                return (1, float("inf"))
            return (0, record.response_time_ms)
        if column == "detected_ip":
            if not record.detected_ip:
                return (1, "")
            return (0, record.detected_ip)
        if column == "checked_at":
            if record.last_checked_at is None:
                return (1, datetime.min)
            return (0, record.last_checked_at)
        return (0, record.address)

    def _address_sort_key(self, record: ProxyRecord) -> tuple[tuple[int | str, ...], int]:
        host_parts: list[int | str] = []
        for part in record.host.split("."):
            if part.isdigit():
                host_parts.append(int(part))
            else:
                host_parts.append(part.lower())
        return (tuple(host_parts), record.port)

    def validate_selected(self) -> None:
        selected_records = self._get_selected_records()
        if not selected_records:
            messagebox.showinfo("No selection", "Select one or more rows first.")
            return
        self._start_validation(selected_records, "selected proxies")

    def validate_filtered(self) -> None:
        if not self.filtered_proxies:
            messagebox.showinfo("No data", "There are no filtered proxies to validate.")
            return
        self._start_validation(self.filtered_proxies, "filtered proxies")

    def _start_validation(self, records: list[ProxyRecord], label: str) -> None:
        if self._worker_active():
            messagebox.showinfo("Busy", "A background task is already running.")
            return

        self.cancel_event = threading.Event()
        self.progress_var.set(0.0)
        self.status_var.set(f"Starting validation for {len(records)} {label}...")

        def progress_callback(completed: int, total: int, record: ProxyRecord) -> None:
            if not self.cancel_event.is_set():
                self.queue.put(("validation_progress", (completed, total, record)))

        def run() -> None:
            try:
                validate_proxies(
                    records,
                    timeout=8.0,
                    max_workers=20,
                    cancel_event=self.cancel_event,
                    progress_callback=progress_callback,
                )
            except Exception as exc:
                self.queue.put(("validation_error", exc))
                return

            if self.cancel_event.is_set():
                self.queue.put(("validation_done", "Validation stopped"))
            else:
                self.queue.put(("validation_done", f"Validation finished for {len(records)} proxies"))

        self.active_worker = threading.Thread(target=run, daemon=True)
        self.active_worker.start()

    def stop_tasks(self) -> None:
        if not self._worker_active():
            self.status_var.set("Idle")
            return
        self.cancel_event.set()
        self.status_var.set("Stopping current task...")

    def copy_selected(self) -> None:
        records = self._get_selected_records()
        if not records:
            messagebox.showinfo("No selection", "Select one or more rows first.")
            return
        self._copy_text("\n".join(record.address for record in records))

    def copy_filtered(self) -> None:
        if not self.filtered_proxies:
            messagebox.showinfo("No data", "There are no filtered rows to copy.")
            return
        self._copy_text("\n".join(record.address for record in self.filtered_proxies))

    def copy_full_info(self) -> None:
        records = self._get_selected_records() or self.filtered_proxies
        if not records:
            messagebox.showinfo("No data", "There are no rows to copy.")
            return
        lines = []
        for record in records:
            response_ms = str(record.response_time_ms) if record.response_time_ms is not None else ""
            lines.append(
                f"{record.address} | {record.protocol} | {record.country} | "
                f"{record.anonymity} | {record.status} | {response_ms}"
            )
        self._copy_text("\n".join(lines))

    def _copy_text(self, text: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(text)
        self.status_var.set(f"Copied {len(text.splitlines())} line(s) at {datetime.now():%H:%M:%S}")

    def _get_selected_records(self) -> list[ProxyRecord]:
        selected_addresses = {self.tree.item(item_id, "values")[0] for item_id in self.tree.selection()}
        return [record for record in self.filtered_proxies if record.address in selected_addresses]

    def _worker_active(self) -> bool:
        return self.active_worker is not None and self.active_worker.is_alive()
