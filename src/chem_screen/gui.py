"""Desktop interface for the chemical synonym and screening workflows."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from queue import Empty, Queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from chem_screen.cli import run_screening
from chem_screen.synonyms_cli import generate_synonyms

_SYNONYMS = "synonyms"
_SCREENING = "screening"


def _application_directory() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd()


def run_workflow(
    mode: str,
    input_path: Path,
    output_path: Path,
    fenaroli_pdf: Path | None = None,
    progress: Callable[[str], None] | None = None,
) -> None:
    if mode == _SYNONYMS:
        generate_synonyms(input_path, output_path, progress)
    elif mode == _SCREENING:
        run_screening(input_path, output_path, fenaroli_pdf, progress)
    else:
        raise ValueError(f"Unknown workflow: {mode}")


class ScreeningApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.directory = _application_directory()
        self.mode = tk.StringVar(value=_SYNONYMS)
        self.input_path = tk.StringVar()
        self.output_path = tk.StringVar()
        self.pdf_path = tk.StringVar()
        self.progress_messages: Queue[str] = Queue()
        self.worker_running = False

        root.title("Chemical Regulatory Screening")
        root.minsize(620, 370)

        frame = ttk.Frame(root, padding=20)
        frame.grid(sticky="nsew")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        frame.columnconfigure(1, weight=1)

        ttk.Label(
            frame,
            text="Choose a workflow",
            font=("", 14, "bold"),
        ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 10))
        ttk.Radiobutton(
            frame,
            text="Find synonyms from chemicals.csv",
            variable=self.mode,
            value=_SYNONYMS,
            command=self._mode_changed,
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=3)
        ttk.Radiobutton(
            frame,
            text="Screen names in chemicalsWithSynonyms.csv",
            variable=self.mode,
            value=_SCREENING,
            command=self._mode_changed,
        ).grid(row=2, column=0, columnspan=3, sticky="w", pady=3)

        ttk.Separator(frame).grid(
            row=3, column=0, columnspan=3, sticky="ew", pady=12
        )
        ttk.Label(frame, text="Input CSV").grid(row=4, column=0, sticky="w", pady=5)
        self._path_entry(frame, self.input_path, 4, self._choose_input)
        ttk.Label(frame, text="Output file").grid(row=5, column=0, sticky="w", pady=5)
        self._path_entry(frame, self.output_path, 5, self._choose_output)
        self.pdf_label = ttk.Label(frame, text="Handbook PDF (optional)")
        self.pdf_label.grid(row=6, column=0, sticky="w", pady=5)
        self.pdf_entry = ttk.Entry(frame, textvariable=self.pdf_path)
        self.pdf_entry.grid(row=6, column=1, sticky="ew", padx=8, pady=5)
        self.pdf_button = ttk.Button(
            frame,
            text="Browse...",
            command=self._choose_pdf,
        )
        self.pdf_button.grid(row=6, column=2, pady=5)

        self.status = tk.StringVar(value="Ready.")
        ttk.Label(frame, textvariable=self.status, wraplength=560).grid(
            row=7, column=0, columnspan=3, sticky="w", pady=(12, 8)
        )
        self.progress_bar = ttk.Progressbar(frame, mode="indeterminate")
        self.progress_bar.grid(
            row=8,
            column=0,
            columnspan=3,
            sticky="ew",
            pady=(0, 8),
        )
        self.progress_bar.grid_remove()
        self.run_button = ttk.Button(
            frame,
            text="Find synonyms",
            command=self._start,
        )
        self.run_button.grid(row=9, column=2, sticky="e", pady=(4, 0))

        self._mode_changed()

    @staticmethod
    def _path_entry(
        parent: ttk.Frame,
        variable: tk.StringVar,
        row: int,
        browse: Callable[[], None],
    ) -> None:
        ttk.Entry(parent, textvariable=variable).grid(
            row=row,
            column=1,
            sticky="ew",
            padx=8,
            pady=5,
        )
        ttk.Button(parent, text="Browse...", command=browse).grid(
            row=row,
            column=2,
            pady=5,
        )

    def _mode_changed(self) -> None:
        screening = self.mode.get() == _SCREENING
        self.input_path.set(
            str(
                self.directory
                / ("chemicalsWithSynonyms.csv" if screening else "chemicals.csv")
            )
        )
        self.output_path.set(
            str(
                self.directory
                / ("results.csv" if screening else "chemicalsWithSynonyms.csv")
            )
        )
        self.run_button.configure(
            text="Run screening" if screening else "Find synonyms"
        )
        for widget in (self.pdf_label, self.pdf_entry, self.pdf_button):
            widget.state(["!disabled"] if screening else ["disabled"])
        self.status.set(
            "Review the generated synonyms CSV before screening."
            if screening
            else "Synonyms are fetched from PubChem and saved for your review."
        )

    def _choose_input(self) -> None:
        selected = filedialog.askopenfilename(
            title="Choose input CSV",
            initialdir=self.directory,
            filetypes=(("CSV files", "*.csv"), ("All files", "*.*")),
        )
        if selected:
            self.input_path.set(selected)

    def _choose_output(self) -> None:
        screening = self.mode.get() == _SCREENING
        selected = filedialog.asksaveasfilename(
            title="Choose output file",
            initialdir=self.directory,
            initialfile=Path(self.output_path.get()).name,
            defaultextension=".csv",
            filetypes=(
                (("CSV files", "*.csv"), ("JSON files", "*.json"), ("All files", "*.*"))
                if screening
                else (("CSV files", "*.csv"), ("All files", "*.*"))
            ),
        )
        if selected:
            self.output_path.set(selected)

    def _choose_pdf(self) -> None:
        selected = filedialog.askopenfilename(
            title="Choose Fenaroli handbook PDF",
            initialdir=self.directory,
            filetypes=(("PDF files", "*.pdf"), ("All files", "*.*")),
        )
        if selected:
            self.pdf_path.set(selected)

    def _start(self) -> None:
        input_value = self.input_path.get().strip()
        output_value = self.output_path.get().strip()
        pdf_value = self.pdf_path.get().strip()
        if not output_value:
            messagebox.showerror("Output required", "Choose an output file.")
            return
        input_path = Path(input_value)
        output_path = Path(output_value)
        pdf_path = Path(pdf_value) if pdf_value else None

        if not input_path.is_file():
            messagebox.showerror("Input not found", f"Could not find:\n{input_path}")
            return
        if pdf_path is not None and not pdf_path.is_file():
            messagebox.showerror("PDF not found", f"Could not find:\n{pdf_path}")
            return
        if output_path.exists() and not messagebox.askyesno(
            "Replace existing file?",
            f"This will replace:\n{output_path}\n\nContinue?",
        ):
            return

        mode = self.mode.get()
        self.run_button.configure(state="disabled")
        self.status.set("Starting...")
        self._clear_progress_messages()
        self.worker_running = True
        self.progress_bar.grid()
        self.progress_bar.start(12)
        self.root.after(100, self._show_progress)
        worker = threading.Thread(
            target=self._run_in_background,
            args=(mode, input_path, output_path, pdf_path),
            daemon=True,
        )
        worker.start()

    def _run_in_background(
        self,
        mode: str,
        input_path: Path,
        output_path: Path,
        pdf_path: Path | None,
    ) -> None:
        try:
            run_workflow(
                mode,
                input_path,
                output_path,
                pdf_path,
                self.progress_messages.put,
            )
        except Exception as error:
            self.root.after(
                0,
                self._show_error,
                f"{type(error).__name__}: {error}",
            )
        else:
            self.root.after(0, self._show_success, output_path)

    def _show_progress(self) -> None:
        if not self.worker_running:
            return
        latest_message = None
        while True:
            try:
                latest_message = self.progress_messages.get_nowait()
            except Empty:
                break
        if latest_message is not None:
            self.status.set(latest_message)
        if self.worker_running:
            self.root.after(100, self._show_progress)

    def _clear_progress_messages(self) -> None:
        while True:
            try:
                self.progress_messages.get_nowait()
            except Empty:
                return

    def _show_error(self, error: str) -> None:
        self.worker_running = False
        self.progress_bar.stop()
        self.progress_bar.grid_remove()
        self.run_button.configure(state="normal")
        self.status.set("The operation failed.")
        messagebox.showerror("Operation failed", error)

    def _show_success(self, output_path: Path) -> None:
        self.worker_running = False
        self.progress_bar.stop()
        self.progress_bar.grid_remove()
        self.run_button.configure(state="normal")
        self.status.set(f"Finished. Output saved to {output_path}")
        messagebox.showinfo(
            "Finished",
            f"Output saved to:\n{output_path}",
        )


def main() -> None:
    root = tk.Tk()
    ScreeningApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
