"""Image Studio page: generate images locally, preview, save/copy, and browse the gallery."""
import io
import itertools
import logging
import shutil
import threading
import tkinter as tk
from datetime import datetime, timezone
from tkinter import filedialog, messagebox, ttk

from ai import assistant
from features import imagegen
from features.settings import get_setting, set_setting
from ui.theme import ACCENT, BG, BLUE, CARD, DIM, ERR, FONT, GREEN, GREY, MUTED, OK, RED, SLATE, WHITE
from ui.widgets import alive, button, textbox

log = logging.getLogger("satvex.images")
_job_ids = itertools.count(1)
THUMB = 150
PER_ROW = 5


def _local_time(utc_text):
    """SQLite CURRENT_TIMESTAMP is UTC; show it in the computer's local time."""
    try:
        dt = datetime.strptime(utc_text[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).astimezone()
        return dt.strftime("%d %b %Y, %H:%M")
    except (TypeError, ValueError):
        return utc_text or ""


class ImagesMixin:
    def init_images(self):
        self.image_job = None          # {"id", "cancel"} while generating from Image Studio
        self.selected_image_id = None
        self.img_widgets = {}

    # ------------------------------------------------------------------ page
    def show_image_studio(self, selected_id=None):
        self.clear(page="images")
        self.img_widgets = {}
        if selected_id is not None:
            self.selected_image_id = selected_id
        self.heading("Image Studio", "Create images on this computer with Stable Diffusion Turbo - private, and offline "
                                     "after a one-time model download. Tip: in chat, type \"draw a ...\".")
        missing = imagegen.missing_packages()
        if missing:
            self._image_install_card(missing)
            return

        form = tk.Frame(self.body, bg=CARD)
        form.pack(fill="x", padx=36, pady=4)
        tk.Label(form, text="Describe your image", fg=WHITE, bg=CARD, font=(FONT, 11, "bold")).pack(anchor="w", padx=16, pady=(14, 4))
        prompt = textbox(form, height=3)
        prompt.pack(fill="x", padx=16)
        prompt.insert("1.0", get_setting("img_last_prompt") or "")
        prompt.bind("<Control-Return>", lambda e: (self.start_image_job(), "break")[1])

        opts = tk.Frame(form, bg=CARD)
        opts.pack(fill="x", padx=16, pady=(10, 4))
        combos = {}
        for label, key, values, width in (("Style", "img_style", list(imagegen.STYLES), 14),
                                          ("Size", "img_size", list(imagegen.SIZES), 18),
                                          ("Quality", "img_quality", list(imagegen.QUALITY), 18)):
            box = tk.Frame(opts, bg=CARD)
            box.pack(side="left", padx=(0, 14))
            tk.Label(box, text=label, fg=MUTED, bg=CARD, font=(FONT, 9)).pack(anchor="w")
            c = ttk.Combobox(box, values=values, state="readonly", width=width)
            c.set(get_setting(key) if get_setting(key) in values else values[0])
            c.pack(anchor="w")
            combos[key] = c
        box = tk.Frame(opts, bg=CARD)
        box.pack(side="left")
        tk.Label(box, text="Seed (blank = random)", fg=MUTED, bg=CARD, font=(FONT, 9)).pack(anchor="w")
        seed = tk.Entry(box, width=12, font=(FONT, 10), bg=BG, fg=WHITE, insertbackground=WHITE, relief="flat",
                        highlightthickness=1, highlightbackground="#2a3242")
        seed.pack(anchor="w", ipady=3)

        actions = tk.Frame(form, bg=CARD)
        actions.pack(fill="x", padx=16, pady=(10, 4))
        gen = button(actions, "Generate  (Ctrl+Enter)", self.start_image_job, BLUE)
        gen.pack(side="left")
        improve = button(actions, "✨ Improve prompt with AI", self.improve_image_prompt, GREEN)
        improve.pack(side="left", padx=8)
        if imagegen.is_loaded():
            button(actions, "Unload model (free RAM)", self.unload_image_model, GREY, small=True).pack(side="right")

        progress = ttk.Progressbar(form, mode="determinate", length=420, maximum=100)
        progress.pack(anchor="w", padx=16, pady=(8, 2))
        first = "" if imagegen.model_downloaded() else \
            "First image: the model (~2.6 GB) downloads once, which needs internet and can take several minutes."
        status = tk.Label(form, text=first or "Ready.", fg=MUTED, bg=CARD, font=(FONT, 9), anchor="w", justify="left",
                          wraplength=720)
        status.pack(fill="x", padx=16, pady=(0, 14))
        self.img_widgets = {"prompt": prompt, "seed": seed, "generate": gen, "improve": improve,
                            "progress": progress, "status": status, **combos}
        if self.image_job is not None:
            self._image_busy_ui(True)

        self._image_preview()
        self._image_gallery()
        prompt.focus_set()

    def _image_install_card(self, missing):
        card = tk.Frame(self.body, bg=CARD)
        card.pack(fill="x", padx=36, pady=6)
        tk.Label(card, text="Image generation isn't installed yet", fg=WHITE, bg=CARD, font=(FONT, 13, "bold")).pack(anchor="w", padx=16, pady=(14, 6))
        for line in ("1. Close SATVEX.",
                     "2. Double-click Install_Image_Generation.bat in the SATVEX folder (installs about 1 GB).",
                     "3. Start SATVEX and come back here. The first image downloads the model (~2.6 GB) once.",
                     "Runs on your processor - no graphics card needed. About 5-20 seconds per image on a modern laptop."):
            tk.Label(card, text=line, fg=WHITE if line[0].isdigit() else MUTED, bg=CARD, font=(FONT, 10),
                     anchor="w", justify="left", wraplength=720).pack(anchor="w", padx=16, pady=2)
        tk.Label(card, text="Missing packages: " + ", ".join(missing), fg=DIM, bg=CARD, font=(FONT, 8)).pack(anchor="w", padx=16, pady=(8, 2))
        row = tk.Frame(card, bg=CARD)
        row.pack(anchor="w", padx=16, pady=(6, 14))
        import database
        button(row, "Open SATVEX folder", lambda: self.open_file(database.BASE_DIR), GREY).pack(side="left")

    # ------------------------------------------------------------------ preview + gallery
    def _image_preview(self):
        items = imagegen.list_images(1) if self.selected_image_id is None else [imagegen.get_image(self.selected_image_id)]
        item = items[0] if items and items[0] else None
        if item is None:
            return
        self.selected_image_id = item["id"]
        self.section("Preview")
        card = tk.Frame(self.body, bg=CARD)
        card.pack(fill="x", padx=36, pady=4)
        exists = item["path"].exists()
        thumb = self.image_thumbnail(card, item["path"] if exists else None, 512, bg=CARD, label=item["filename"])
        thumb.pack(side="left", padx=14, pady=14, anchor="n")
        info = tk.Frame(card, bg=CARD)
        info.pack(side="left", fill="both", expand=True, padx=(4, 14), pady=14)
        tk.Label(info, text=item["prompt"], fg=WHITE, bg=CARD, font=(FONT, 11, "bold"), wraplength=330,
                 justify="left", anchor="w").pack(anchor="w")
        details = (f"{item['width']}×{item['height']}  ·  {item['steps']} step(s)  ·  style: {item['style']}\n"
                   f"seed {item['seed']}  ·  {item['seconds'] or 0:.0f} s  ·  {_local_time(item['created_at'])}")
        tk.Label(info, text=details, fg=MUTED, bg=CARD, font=(FONT, 9), justify="left").pack(anchor="w", pady=(4, 10))
        for label, fn, color in (("Open full size", lambda: self.open_file(item["path"]), BLUE),
                                 ("Save as...", lambda: self.save_image_as(item), SLATE),
                                 ("Copy image", lambda: self.copy_image(item), SLATE),
                                 ("New variation", lambda: self.image_variation(item), GREEN),
                                 ("Reuse settings (same seed)", lambda: self.reuse_image_settings(item), GREY),
                                 ("Delete", lambda: self.delete_image_confirm(item), RED)):
            b = button(info, label, fn, color, small=True)
            b.pack(anchor="w", pady=2, fill="x")
            if not exists and label not in ("Delete", "Reuse settings (same seed)"):
                b.configure(state="disabled")

    def _image_gallery(self):
        items = imagegen.list_images(60)
        if not items:
            self.empty("No images yet. Describe one above and click Generate.")
            return
        self.section(f"Gallery ({len(items)})")
        grid = tk.Frame(self.body, bg=BG)
        grid.pack(anchor="w", padx=36, pady=(0, 24))
        for i, item in enumerate(items):
            cell = tk.Frame(grid, bg=BLUE if item["id"] == self.selected_image_id else CARD, padx=3, pady=3)
            cell.grid(row=i // PER_ROW, column=i % PER_ROW, padx=4, pady=4)
            thumb = self.image_thumbnail(cell, item["path"] if item["path"].exists() else None, THUMB, bg=CARD,
                                         label=item["prompt"][:20])
            thumb.pack()
            thumb.unbind("<Button-1>")
            thumb.bind("<Button-1>", lambda e, x=item["id"]: self.show_image_studio(selected_id=x))
            thumb.bind("<Button-3>", lambda e, it=item: self._image_menu(e, it))
            tk.Label(cell, text=item["prompt"][:22] + ("…" if len(item["prompt"]) > 22 else ""), fg=MUTED,
                     bg=cell["bg"], font=(FONT, 8), width=20).pack()

    def _image_menu(self, event, item):
        menu = tk.Menu(self.root, tearoff=0, bg=CARD, fg=WHITE, activebackground=BLUE)
        menu.add_command(label="Open full size", command=lambda: self.open_file(item["path"]))
        menu.add_command(label="Save as...", command=lambda: self.save_image_as(item))
        menu.add_command(label="Copy image", command=lambda: self.copy_image(item))
        menu.add_separator()
        menu.add_command(label="Delete", command=lambda: self.delete_image_confirm(item))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    # ------------------------------------------------------------------ actions
    def _image_form_values(self):
        w = self.img_widgets
        values = {"prompt": w["prompt"].get("1.0", "end").strip(), "style": w["img_style"].get(),
                  "size": w["img_size"].get(), "quality": w["img_quality"].get(), "seed": w["seed"].get().strip()}
        for key in ("img_style", "img_size", "img_quality"):
            set_setting(key, w[key].get())
        set_setting("img_last_prompt", values["prompt"])
        return values

    def start_image_job(self):
        if self.image_job is not None:
            self.image_job["cancel"].set()
            self._image_status("Stopping...")
            return
        if not alive(self.img_widgets.get("prompt")):
            return
        v = self._image_form_values()
        if not v["prompt"]:
            self._image_status("Describe the image first.", ERR)
            return
        if v["seed"] and not v["seed"].isdigit():
            self._image_status("Seed must be a whole number (or leave it blank).", ERR)
            return
        if imagegen.is_busy():
            self._image_status("An image is already being generated (from chat). Wait for it to finish.", ERR)
            return
        job = {"id": next(_job_ids), "cancel": threading.Event()}
        self.image_job = job
        self._image_busy_ui(True)

        def put(kind, payload=None):
            self.ui_queue.put(("image_evt", (job["id"], kind, payload)))

        def run():
            try:
                rec = imagegen.generate(v["prompt"], v["style"], v["size"], v["quality"], v["seed"] or None,
                                        progress=lambda s, n: put("progress", (s, n)),
                                        status=lambda m: put("status", m), cancel=job["cancel"])
                put("done", rec["id"])
            except imagegen.ImageGenCancelled:
                put("cancelled")
            except imagegen.ImageGenError as exc:
                put("error", str(exc))
            except Exception as exc:
                log.exception("Image generation failed")
                put("error", f"Image generation failed: {exc}")
        threading.Thread(target=run, name="satvex-image", daemon=True).start()

    def handle_image_event(self, job_id, kind, payload):
        job = self.image_job
        if job is None or job["id"] != job_id:
            return
        if kind == "status":
            self._image_status(payload)
        elif kind == "progress":
            step, total = payload
            bar = self.img_widgets.get("progress")
            if alive(bar):
                bar.configure(value=int(step / max(1, total) * 100))
            self._image_status(f"Generating... step {step} of {total}")
        else:
            self.image_job = None
            if kind == "done":
                self.selected_image_id = payload
                if self.current_page == "images":
                    self.show_image_studio(selected_id=payload)
                    rec = imagegen.get_image(payload)
                    self._image_status(f"Done in {rec['seconds']:.0f} s. Saved to {rec['path']}", OK)
                else:
                    self.set_chat_status("Your image is ready in Image Studio.")
            else:
                self._image_busy_ui(False)
                self._image_status("Stopped." if kind == "cancelled" else payload, MUTED if kind == "cancelled" else ERR)

    def _image_busy_ui(self, busy):
        w = self.img_widgets
        if alive(w.get("generate")):
            if busy:
                w["generate"].configure(text="■ Stop", bg=RED, activebackground=RED)
            else:
                w["generate"].configure(text="Generate  (Ctrl+Enter)", bg=BLUE, activebackground=BLUE)
        if alive(w.get("progress")):
            w["progress"].configure(value=0)
        if busy:
            self._image_status("Starting...")

    def _image_status(self, text, color=None):
        label = self.img_widgets.get("status")
        if alive(label):
            label.configure(text=text, fg=color or MUTED)

    def improve_image_prompt(self):
        w = self.img_widgets
        idea = w["prompt"].get("1.0", "end").strip() if alive(w.get("prompt")) else ""
        if not idea:
            self._image_status("Type a short idea first, e.g. 'a fox in a library'.", ERR)
            return
        w["improve"].configure(state="disabled")
        self._image_status("Asking your local AI to improve the prompt...")

        def run():
            try:
                better = assistant.enhance_image_prompt(idea)
                err = None
            except Exception as exc:
                better, err = None, assistant.friendly_error(exc)

            def apply():
                if alive(w.get("improve")):
                    w["improve"].configure(state="normal")
                if better and alive(w.get("prompt")):
                    w["prompt"].delete("1.0", "end")
                    w["prompt"].insert("1.0", better)
                    self._image_status("Prompt improved - edit it if you like, then Generate.", ACCENT)
                elif err:
                    self._image_status(err.replace("**", ""), ERR)
            self.ui_queue.put(("call", apply))
        threading.Thread(target=run, daemon=True).start()

    def image_variation(self, item):
        self._fill_form(item, keep_seed=False)
        self.start_image_job()

    def reuse_image_settings(self, item):
        self._fill_form(item, keep_seed=True)
        self._image_status("Settings loaded - change the prompt or style, then Generate.", ACCENT)

    def _fill_form(self, item, keep_seed):
        w = self.img_widgets
        if not alive(w.get("prompt")):
            return
        w["prompt"].delete("1.0", "end")
        w["prompt"].insert("1.0", item["prompt"])
        if item["style"] in imagegen.STYLES:
            w["img_style"].set(item["style"])
        size = next((k for k, v in imagegen.SIZES.items() if v == (item["width"], item["height"])), None)
        if size:
            w["img_size"].set(size)
        quality = next((k for k, v in imagegen.QUALITY.items() if v == item["steps"]), None)
        if quality:
            w["img_quality"].set(quality)
        w["seed"].delete(0, "end")
        if keep_seed:
            w["seed"].insert(0, str(item["seed"]))

    def save_image_as(self, item):
        target = filedialog.asksaveasfilename(defaultextension=".png", initialfile=item["filename"], parent=self.root,
                                              filetypes=[("PNG image", "*.png"), ("JPEG image", "*.jpg")])
        if not target:
            return
        try:
            if target.lower().endswith((".jpg", ".jpeg")):
                from PIL import Image
                with Image.open(item["path"]) as img:
                    img.convert("RGB").save(target, quality=92)
            else:
                shutil.copy2(item["path"], target)
            self._image_status(f"Saved to {target}", OK)
        except Exception as exc:
            messagebox.showerror("Save image", str(exc), parent=self.root)

    def copy_image(self, item):
        """Copy the image to the Windows clipboard (paste into Word, WhatsApp, Paint...)."""
        try:
            import win32clipboard
            from PIL import Image
            with Image.open(item["path"]) as img:
                out = io.BytesIO()
                img.convert("RGB").save(out, "BMP")
            data = out.getvalue()[14:]  # strip the BMP file header -> DIB
            win32clipboard.OpenClipboard()
            try:
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardData(win32clipboard.CF_DIB, data)
            finally:
                win32clipboard.CloseClipboard()
            self._image_status("Image copied to the clipboard.", OK)
        except Exception as exc:
            messagebox.showerror("Copy image", f"Couldn't copy the image:\n{exc}", parent=self.root)

    def delete_image_confirm(self, item):
        if messagebox.askyesno("Delete image", f"Delete this image?\n\n{item['prompt'][:120]}", parent=self.root):
            imagegen.delete_image(item["id"])
            if self.selected_image_id == item["id"]:
                self.selected_image_id = None
            self.show_image_studio()

    def unload_image_model(self):
        if imagegen.is_busy():
            self._image_status("Wait for the current image to finish first.", ERR)
            return
        imagegen.unload()
        self.show_image_studio()
        self._image_status("Model unloaded - RAM freed. It reloads automatically next time.", OK)
