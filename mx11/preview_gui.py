"""Optional, multilingual Tkinter preview/tuning window for the MX11.

A thin shell over :mod:`mx11.preview` (rendering/stats) and :mod:`mx11.i18n`
(UI strings): pick a source (image, text, or QR), tune the per-call print
parameters with live feedback, see the exact 1-bit result with its blank feed
strip and statistics, export the printable PNG, print straight to the device,
and switch the interface language on the fly.

This module is intentionally NOT imported by the core library or the test
suite: it requires ``tkinter`` and a display, which headless CI does not have.
All logic worth testing lives in :mod:`mx11.preview` and :mod:`mx11.i18n`.
Launch it with the ``mx11-preview`` console command or ``python -m
mx11.preview_gui``.
"""
from __future__ import annotations

import argparse
import threading
import tkinter as tk
from tkinter import filedialog, ttk

from PIL import ImageTk

from mx11 import i18n, imaging, preview
from mx11.printer import DEFAULT_ENERGY, DEFAULT_FEED_LINES, MX11Printer

# Display width for the preview; the true print width is 384px.
_PREVIEW_DISPLAY_WIDTH = 300


class PreviewApp:
    """The whole window. Widgets drive :mod:`mx11.preview`; labels come from
    :mod:`mx11.i18n` and are rebuilt when the language changes."""

    def __init__(self, root: tk.Tk, address: str | None = None) -> None:
        self.root = root
        self._lang = i18n.DEFAULT_LANGUAGE
        self._photo = None  # keep a reference so Tk does not GC the image
        self._preview_image = None  # last rendered 1-bit image (what prints)

        # State lives in Tk variables so rebuilding the controls (on a language
        # switch) preserves the user's current values.
        self._kind = tk.StringVar(value="image")
        self._image_path = tk.StringVar()
        self._text_value = tk.StringVar(value="Hola")
        self._threshold = tk.IntVar(value=imaging.DEFAULT_THRESHOLD)
        self._dither = tk.BooleanVar(value=True)
        self._rotate = tk.IntVar(value=0)
        self._font_size = tk.IntVar(value=imaging.DEFAULT_FONT_SIZE)
        self._feed_lines = tk.IntVar(value=DEFAULT_FEED_LINES)
        self._energy = tk.IntVar(value=DEFAULT_ENERGY)
        self._address_var = tk.StringVar(value=address or "")
        self._status = tk.StringVar()
        self._text_value.trace_add("write", lambda *_: self._render())

        self._build_preview_pane()
        self._controls = None
        self._build_controls()
        self._apply_title()
        self._render()

    def _t(self, key: str) -> str:
        return i18n.translate(key, self._lang)

    def _apply_title(self) -> None:
        self.root.title(self._t("window_title"))

    # -- layout ---------------------------------------------------------- #
    def _build_preview_pane(self) -> None:
        right = ttk.Frame(self.root, padding=10)
        right.grid(row=0, column=1, sticky="nsew")
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(0, weight=1)
        self._canvas = tk.Canvas(
            right, width=_PREVIEW_DISPLAY_WIDTH, bg="#ffffff",
            highlightthickness=1, highlightbackground="#ccc",
        )
        self._canvas.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(right, orient="vertical", command=self._canvas.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self._canvas.configure(yscrollcommand=scroll.set)
        right.rowconfigure(0, weight=1)

    def _build_controls(self) -> None:
        if self._controls is not None:
            self._controls.destroy()
        c = ttk.Frame(self.root, padding=10)
        c.grid(row=0, column=0, sticky="ns")
        self._controls = c

        # Language picker (endonyms shown, codes stored).
        ttk.Label(c, text=self._t("language")).grid(row=0, column=0, sticky="w")
        combo = ttk.Combobox(
            c, values=list(i18n.LANGUAGES.values()), state="readonly", width=14
        )
        combo.set(i18n.LANGUAGES[self._lang])
        combo.grid(row=0, column=1, columnspan=2, sticky="w")
        combo.bind("<<ComboboxSelected>>", self._on_language)

        ttk.Separator(c, orient="horizontal").grid(
            row=1, column=0, columnspan=3, sticky="we", pady=8
        )

        ttk.Label(c, text=self._t("source")).grid(row=2, column=0, sticky="w", columnspan=3)
        for i, (key, kind) in enumerate(
            (("kind_image", "image"), ("kind_text", "text"), ("kind_qr", "qr"))
        ):
            ttk.Radiobutton(
                c, text=self._t(key), value=kind, variable=self._kind,
                command=self._render,
            ).grid(row=3, column=i, sticky="w")

        image_row = ttk.Frame(c)
        image_row.grid(row=4, column=0, columnspan=3, sticky="we", pady=(6, 0))
        ttk.Button(image_row, text=self._t("browse"), command=self._browse_image).grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(image_row, textvariable=self._image_path, width=28).grid(
            row=0, column=1, sticky="w", padx=(6, 0)
        )

        text_row = ttk.Frame(c)
        text_row.grid(row=5, column=0, columnspan=3, sticky="we", pady=(6, 0))
        ttk.Label(text_row, text=self._t("content")).grid(row=0, column=0, sticky="w")
        ttk.Entry(text_row, textvariable=self._text_value, width=30).grid(
            row=0, column=1, sticky="we", padx=(6, 0)
        )

        self._add_scale(c, 6, self._t("threshold"), self._threshold, 0, 255)
        ttk.Checkbutton(
            c, text=self._t("dither"), variable=self._dither, command=self._render
        ).grid(row=7, column=0, columnspan=2, sticky="w", pady=(6, 0))

        ttk.Label(c, text=self._t("rotation")).grid(row=8, column=0, sticky="w", pady=(6, 0))
        ttk.OptionMenu(
            c, self._rotate, self._rotate.get(), 0, 90, 180, 270,
            command=lambda _: self._render(),
        ).grid(row=8, column=1, sticky="w", pady=(6, 0))

        self._add_scale(c, 9, self._t("font_size"), self._font_size, 8, 120)
        self._add_scale(c, 10, self._t("feed_lines"), self._feed_lines, 0, 255)
        self._add_scale(c, 11, self._t("energy"), self._energy, 0, 0xFFFF, 256)

        ttk.Label(c, text=self._t("ble_address")).grid(
            row=12, column=0, columnspan=3, sticky="w", pady=(6, 0)
        )
        ttk.Entry(c, textvariable=self._address_var, width=30).grid(
            row=13, column=0, columnspan=3, sticky="we"
        )

        actions = ttk.Frame(c)
        actions.grid(row=14, column=0, columnspan=3, sticky="we", pady=(10, 0))
        ttk.Button(actions, text=self._t("export_png"), command=self._export_png).grid(
            row=0, column=0, sticky="w"
        )
        self._print_btn = ttk.Button(actions, text=self._t("print"), command=self._print)
        self._print_btn.grid(row=0, column=1, sticky="w", padx=(6, 0))

        self._stats = ttk.Label(c, justify="left", anchor="w")
        self._stats.grid(row=15, column=0, columnspan=3, sticky="we", pady=(10, 0))
        ttk.Label(c, textvariable=self._status, foreground="#555").grid(
            row=16, column=0, columnspan=3, sticky="we", pady=(6, 0)
        )

    def _add_scale(self, parent, row, label, var, lo, hi, resolution=1) -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=(6, 0))
        tk.Scale(
            parent, from_=lo, to=hi, orient="horizontal", variable=var,
            resolution=resolution, length=200, command=lambda _: self._render(),
        ).grid(row=row, column=1, columnspan=2, sticky="we", pady=(6, 0))

    # -- behaviour ------------------------------------------------------- #
    def _on_language(self, event) -> None:
        endonym = event.widget.get()
        for code, name in i18n.LANGUAGES.items():
            if name == endonym:
                self._lang = code
                break
        self._build_controls()
        self._apply_title()
        self._render()

    def _kind_and_value(self):
        kind = self._kind.get()
        if kind == "image":
            return kind, self._image_path.get()
        return kind, self._text_value.get()

    def _render(self) -> None:
        kind, value = self._kind_and_value()
        if not value:
            self._status.set(self._t("status_choose_source"))
            self._canvas.delete("all")
            self._preview_image = None
            return
        try:
            image = preview.build_preview(
                kind, value,
                dither=self._dither.get(), threshold=self._threshold.get(),
                rotate=self._rotate.get(), font_size=self._font_size.get(),
            )
        except Exception as exc:  # bad path, unreadable image, etc.
            self._status.set(self._t("status_preview_error").format(error=exc))
            self._canvas.delete("all")
            self._preview_image = None
            return

        self._preview_image = image
        annotated = preview.annotate(image, feed_lines=self._feed_lines.get())
        scale = _PREVIEW_DISPLAY_WIDTH / annotated.width
        display = annotated.resize(
            (_PREVIEW_DISPLAY_WIDTH, max(1, round(annotated.height * scale)))
        )
        self._photo = ImageTk.PhotoImage(display)
        self._canvas.delete("all")
        self._canvas.create_image(0, 0, anchor="nw", image=self._photo)
        self._canvas.configure(scrollregion=(0, 0, display.width, display.height))

        stats = preview.compute_stats(
            image, feed_lines=self._feed_lines.get(), energy=self._energy.get()
        )
        warn = self._t("stats_long_warning") if stats.exceeds_long_guard else ""
        self._stats.configure(text="\n".join([
            self._t("stats_width").format(width=stats.width_px),
            self._t("stats_rows").format(
                rows=stats.content_rows, mm=f"{stats.content_mm:.0f}"
            ) + warn,
            self._t("stats_with_feed").format(
                rows=stats.total_rows, mm=f"{stats.total_mm:.0f}"
            ),
            self._t("stats_energy").format(energy=f"{stats.energy:04X}"),
        ]))
        self._status.set(self._t("status_preview_updated"))

    def _browse_image(self) -> None:
        path = filedialog.askopenfilename(
            title=self._t("dialog_choose_image"),
            filetypes=[
                (self._t("dialog_images"), "*.png *.jpg *.jpeg *.bmp *.gif"),
                (self._t("dialog_all_files"), "*.*"),
            ],
        )
        if path:
            self._kind.set("image")
            self._image_path.set(path)
            self._render()

    def _export_png(self) -> None:
        if self._preview_image is None:
            self._status.set(self._t("status_nothing_to_export"))
            return
        path = filedialog.asksaveasfilename(
            title=self._t("dialog_save_png"), defaultextension=".png",
            filetypes=[("PNG", "*.png")],
        )
        if path:
            # Export the exact 1-bit image that would be printed.
            self._preview_image.save(path)
            self._status.set(self._t("status_saved").format(path=path))

    def _print(self) -> None:
        kind, value = self._kind_and_value()
        if not value:
            self._status.set(self._t("status_choose_before_print"))
            return
        params = dict(
            kind=kind, value=value,
            dither=self._dither.get(), threshold=self._threshold.get(),
            rotate=self._rotate.get(), font_size=self._font_size.get(),
            feed_lines=self._feed_lines.get(), energy=self._energy.get(),
            address=self._address_var.get().strip() or None,
        )
        self._print_btn.configure(state="disabled")
        self._status.set(self._t("status_printing"))
        threading.Thread(target=self._print_worker, args=(params,), daemon=True).start()

    def _print_worker(self, params: dict) -> None:
        try:
            with MX11Printer(address=params["address"]) as printer:
                if params["kind"] == "image":
                    printer.print_image(
                        params["value"], dither=params["dither"],
                        threshold=params["threshold"], rotate=params["rotate"],
                        feed_lines=params["feed_lines"], energy=params["energy"],
                    )
                elif params["kind"] == "text":
                    printer.print_text(
                        params["value"], font_size=params["font_size"],
                        feed_lines=params["feed_lines"], energy=params["energy"],
                    )
                else:
                    printer.print_qr(
                        params["value"], feed_lines=params["feed_lines"],
                        energy=params["energy"],
                    )
            self._post_status(self._t("status_print_done"))
        except Exception as exc:
            self._post_status(self._t("status_print_error").format(error=exc))
        finally:
            self.root.after(0, lambda: self._print_btn.configure(state="normal"))

    def _post_status(self, message: str) -> None:
        # Marshal back onto the Tk thread; the worker runs off it.
        self.root.after(0, lambda: self._status.set(message))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Multilingual print preview and tuning GUI for the MX11."
    )
    parser.add_argument("--address", help="BLE address of the printer (optional).")
    args = parser.parse_args(argv)

    root = tk.Tk()
    PreviewApp(root, address=args.address)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
