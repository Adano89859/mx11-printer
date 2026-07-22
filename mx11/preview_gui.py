"""Optional, multilingual Tkinter preview/tuning window for the MX11.

A thin shell over :mod:`mx11.preview` (rendering/stats), :mod:`mx11.i18n`
(UI strings), and :mod:`mx11.theme` (ttkbootstrap detection/fallback): pick a
source (image, text, or QR), tune the per-call print parameters with live
feedback, see the exact 1-bit result with its blank feed strip and
statistics, export the printable PNG, print straight to the device, switch
the interface language on the fly, and — when the optional ``[gui]`` extra
(``ttkbootstrap``) is installed — toggle between a light and a dark modern
flat theme.

This module is intentionally NOT imported by the core library or the test
suite: it requires ``tkinter`` and a display, which headless CI does not
have. All logic worth testing lives in :mod:`mx11.preview`, :mod:`mx11.i18n`,
and :mod:`mx11.theme`. Launch it with the ``mx11-preview`` console command or
``python -m mx11.preview_gui``. With no extras installed it falls back to
plain stdlib ``tkinter``/``ttk`` and stays fully functional.
"""
from __future__ import annotations

import argparse
import threading
import tkinter as tk
from tkinter import filedialog
from tkinter import ttk as stdlib_ttk

from PIL import ImageTk

from mx11 import i18n, imaging, preview, theme
from mx11.printer import DEFAULT_ENERGY, DEFAULT_FEED_LINES, MX11Printer

# Display width for the preview; the true print width is 384px.
_PREVIEW_DISPLAY_WIDTH = 300

#: Consistent spacing used across cards and controls (8-12px per the design
#: brief).
_PAD = 10


class PreviewApp:
    """The whole window. Widgets drive :mod:`mx11.preview`; labels come from
    :mod:`mx11.i18n` and are rebuilt when the language changes."""

    def __init__(
        self,
        root: tk.Tk,
        address: str | None = None,
        toolkit: theme.ThemeToolkit | None = None,
    ) -> None:
        self.root = root
        self._toolkit = toolkit or theme.resolve_theme_toolkit()
        # ttkbootstrap widgets are drop-in compatible with stdlib ttk (same
        # grid/options) plus an extra `bootstyle` kwarg, so a single alias
        # lets every widget below stay toolkit-agnostic.
        self._ttk = self._toolkit.module if self._toolkit.available else stdlib_ttk
        self._theme_name = self._toolkit.light_theme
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
        # Registered once here (not in _build_controls, which reruns on every
        # language switch): traces on a Tk variable persist across widget
        # rebuilds, so re-adding it there would stack duplicate callbacks.
        self._kind.trace_add("write", lambda *_: self._on_kind_change())

        self._build_preview_pane()
        self._build_statusbar()
        self._controls = None
        self._build_controls()
        self._apply_title()
        self._render()

    def _t(self, key: str) -> str:
        return i18n.translate(key, self._lang)

    def _bootstyle(self, style: str) -> dict:
        """``{"bootstyle": style}`` when ttkbootstrap is available, else `{}`.

        Lets every widget request emphasis (e.g. the primary Print button)
        without branching at every call site.
        """
        return {"bootstyle": style} if self._toolkit.available else {}

    def _apply_title(self) -> None:
        self.root.title(self._t("window_title"))

    # -- layout ---------------------------------------------------------- #
    def _build_preview_pane(self) -> None:
        right = self._ttk.Frame(self.root, padding=_PAD)
        right.grid(row=0, column=1, sticky="nsew")
        self.root.columnconfigure(0, weight=0)
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=0)
        self._canvas = tk.Canvas(
            right, width=_PREVIEW_DISPLAY_WIDTH, bg="#ffffff",
            highlightthickness=1, highlightbackground="#ccc",
        )
        self._canvas.grid(row=0, column=0, sticky="nsew")
        scroll = self._ttk.Scrollbar(right, orient="vertical", command=self._canvas.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self._canvas.configure(yscrollcommand=scroll.set)
        right.rowconfigure(0, weight=1)

    def _build_statusbar(self) -> None:
        bar = self._ttk.Frame(self.root, padding=(_PAD, 6))
        bar.grid(row=1, column=0, columnspan=2, sticky="we")
        bar.columnconfigure(0, weight=1)
        self._ttk.Label(bar, textvariable=self._status, foreground="#555").grid(
            row=0, column=0, sticky="w"
        )

    def _build_controls(self) -> None:
        if self._controls is not None:
            self._controls.destroy()
        c = self._ttk.Frame(self.root, padding=_PAD)
        c.grid(row=0, column=0, sticky="ns")
        self._controls = c

        top = self._ttk.Frame(c)
        top.grid(row=0, column=0, sticky="we")
        self._ttk.Label(top, text=self._t("language")).grid(row=0, column=0, sticky="w")
        combo = self._ttk.Combobox(
            top, values=list(i18n.LANGUAGES.values()), state="readonly", width=12
        )
        combo.set(i18n.LANGUAGES[self._lang])
        combo.grid(row=0, column=1, sticky="w", padx=(6, 0))
        combo.bind("<<ComboboxSelected>>", self._on_language)

        if self._toolkit.available:
            self._theme_btn = self._ttk.Button(
                top, text=self._theme_button_text(), command=self._toggle_theme,
                **self._bootstyle("secondary-outline"),
            )
            self._theme_btn.grid(row=0, column=2, sticky="e", padx=(12, 0))

        row = 1
        row = self._build_source_card(c, row)
        row = self._build_adjustments_card(c, row)
        self._build_output_card(c, row)

    def _build_source_card(self, parent, row: int) -> int:
        card = self._ttk.LabelFrame(parent, text=self._t("source"), padding=_PAD)
        card.grid(row=row, column=0, sticky="we", pady=(_PAD, 0))

        kinds_row = self._ttk.Frame(card)
        kinds_row.grid(row=0, column=0, sticky="w")
        for i, (key, kind) in enumerate(
            (("kind_image", "image"), ("kind_text", "text"), ("kind_qr", "qr"))
        ):
            # No `command=` here: self._kind's write trace (registered once
            # in __init__) drives visibility + re-render for every change,
            # including programmatic ones (e.g. _browse_image forcing "image").
            self._ttk.Radiobutton(
                kinds_row, text=self._t(key), value=kind, variable=self._kind,
            ).grid(row=0, column=i, sticky="w", padx=(0 if i == 0 else 8, 0))

        self._image_row = self._ttk.Frame(card)
        self._image_row.grid(row=1, column=0, sticky="we", pady=(8, 0))
        self._ttk.Button(
            self._image_row, text=self._t("browse"), command=self._browse_image
        ).grid(row=0, column=0, sticky="w")
        self._ttk.Label(self._image_row, textvariable=self._image_path, width=26).grid(
            row=0, column=1, sticky="w", padx=(6, 0)
        )

        self._text_row = self._ttk.Frame(card)
        self._text_row.grid(row=2, column=0, sticky="we", pady=(8, 0))
        self._ttk.Label(self._text_row, text=self._t("content")).grid(row=0, column=0, sticky="w")
        self._ttk.Entry(self._text_row, textvariable=self._text_value, width=28).grid(
            row=0, column=1, sticky="we", padx=(6, 0)
        )
        self._update_source_visibility()
        return row + 1

    def _build_adjustments_card(self, parent, row: int) -> int:
        card = self._ttk.LabelFrame(
            parent, text=self._t("section_adjustments"), padding=_PAD
        )
        card.grid(row=row, column=0, sticky="we", pady=(_PAD, 0))

        self._add_scale(card, 0, self._t("threshold"), self._threshold, 0, 255)
        self._ttk.Checkbutton(
            card, text=self._t("dither"), variable=self._dither, command=self._render
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))

        self._ttk.Label(card, text=self._t("rotation")).grid(
            row=2, column=0, sticky="w", pady=(6, 0)
        )
        self._ttk.OptionMenu(
            card, self._rotate, self._rotate.get(), 0, 90, 180, 270,
            command=lambda _: self._render(),
        ).grid(row=2, column=1, sticky="w", pady=(6, 0))

        self._add_scale(card, 3, self._t("font_size"), self._font_size, 8, 120)
        self._add_scale(card, 4, self._t("feed_lines"), self._feed_lines, 0, 255)
        self._add_scale(card, 5, self._t("energy"), self._energy, 0, 0xFFFF, 256)
        return row + 1

    def _build_output_card(self, parent, row: int) -> None:
        card = self._ttk.LabelFrame(parent, text=self._t("section_output"), padding=_PAD)
        card.grid(row=row, column=0, sticky="we", pady=(_PAD, 0))

        self._ttk.Label(card, text=self._t("ble_address")).grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        self._ttk.Entry(card, textvariable=self._address_var, width=28).grid(
            row=1, column=0, columnspan=2, sticky="we"
        )

        actions = self._ttk.Frame(card)
        actions.grid(row=2, column=0, columnspan=2, sticky="we", pady=(10, 0))
        self._ttk.Button(
            actions, text=self._t("export_png"), command=self._export_png,
            **self._bootstyle("secondary"),
        ).grid(row=0, column=0, sticky="w")
        self._print_btn = self._ttk.Button(
            actions, text=self._t("print"), command=self._print,
            **self._bootstyle("success"),
        )
        self._print_btn.grid(row=0, column=1, sticky="w", padx=(6, 0))

        self._stats = self._ttk.Label(card, justify="left", anchor="w")
        self._stats.grid(row=3, column=0, columnspan=2, sticky="we", pady=(10, 0))

    def _add_scale(self, parent, row, label, var, lo, hi, resolution=1) -> None:
        # A themed ttk.Scale (ttkbootstrap when available, stdlib ttk in
        # fallback) — unlike the classic tk.Scale this follows the active
        # theme in both light and dark mode. Its trade-off is no built-in
        # `resolution`/integer snapping, so the `command=` callback below
        # snaps the raw float via preview.snap_scale_value and shows the
        # current value in a themed label next to the slider.
        self._ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=(6, 0))
        row_frame = self._ttk.Frame(parent)
        row_frame.grid(row=row, column=1, sticky="we", pady=(6, 0))
        self._ttk.Scale(
            row_frame, from_=lo, to=hi, orient="horizontal", variable=var, length=200,
            command=lambda raw, var=var, lo=lo, hi=hi, res=resolution: (
                self._on_scale_change(raw, var, lo, hi, res)
            ),
        ).grid(row=0, column=0, sticky="we")
        self._ttk.Label(row_frame, textvariable=var, width=6).grid(
            row=0, column=1, sticky="w", padx=(6, 0)
        )

    def _on_scale_change(self, raw_value: str, var: tk.IntVar, lo: int, hi: int, resolution: int) -> None:
        snapped = preview.snap_scale_value(float(raw_value), lo, hi, resolution)
        if snapped != var.get():
            var.set(snapped)
        self._render()

    # -- theming ----------------------------------------------------------- #
    def _theme_button_text(self) -> str:
        next_theme = self._toolkit.next_theme(self._theme_name)
        key = "theme_dark" if next_theme == self._toolkit.dark_theme else "theme_light"
        return self._t(key)

    def _toggle_theme(self) -> None:
        if not self._toolkit.available:
            return
        self._theme_name = self._toolkit.next_theme(self._theme_name)
        self.root.style.theme_use(self._theme_name)
        self._theme_btn.configure(text=self._theme_button_text())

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

    def _on_kind_change(self) -> None:
        self._update_source_visibility()
        self._render()

    def _update_source_visibility(self) -> None:
        """Show only the Source-card fields that apply to the selected kind
        (e.g. hide "Browse…" for text/QR, hide "Content" for an image)."""
        visible = preview.visible_source_fields(self._kind.get())
        if "browse" in visible:
            self._image_row.grid()
        else:
            self._image_row.grid_remove()
        if "content" in visible:
            self._text_row.grid()
        else:
            self._text_row.grid_remove()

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
            # self._kind's write trace updates Source-card visibility on its
            # own; the render here is still needed since image_path changes
            # after the trace already fired.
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


def _build_root(toolkit: theme.ThemeToolkit) -> tk.Tk:
    """Create the window: a themed ttkbootstrap Window when available, or a
    plain stdlib ``tk.Tk`` in fallback mode."""
    if toolkit.available:
        return toolkit.module.Window(themename=toolkit.light_theme)
    return tk.Tk()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Multilingual print preview and tuning GUI for the MX11."
    )
    parser.add_argument("--address", help="BLE address of the printer (optional).")
    args = parser.parse_args(argv)

    toolkit = theme.resolve_theme_toolkit()
    root = _build_root(toolkit)
    PreviewApp(root, address=args.address, toolkit=toolkit)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
