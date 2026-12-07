import csv
import hashlib
import json
import os
import re
from fractions import Fraction
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import time_ns
from urllib.parse import quote, unquote
from uuid import uuid4
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageOps, ImageTk


class RecipeLibrary:
	IMAGE_EXTENSIONS = (".bmp", ".gif", ".jpeg", ".jpg", ".png", ".webp")
	INLINE_TOKEN = re.compile(r"\[\[(recipe|measure):([^|\]\r\n]+)\|([^\]\r\n]*)\]\]")
	# US customary volume units use milliliters as their base. Mass uses grams.
	MEASUREMENT_UNITS = {
		"tsp": ("volume", Fraction("4.92892159375")),
		"tbsp": ("volume", Fraction("14.78676478125")),
		"cup": ("volume", Fraction("236.5882365")),
		"fl oz": ("volume", Fraction("29.5735295625")),
		"mL": ("volume", Fraction(1)),
		"L": ("volume", Fraction(1000)),
		"g": ("mass", Fraction(1)),
		"kg": ("mass", Fraction(1000)),
		"oz": ("mass", Fraction("28.349523125")),
		"lb": ("mass", Fraction("453.59237")),
	}
	SORT_OPTIONS = ("Recently added", "Oldest added", "Alphabetical", "Reverse alphabetical")
	PIN_GOLD = "#c69224"
	ROOTDATA = Path(__file__).resolve().parent / "data"

	def __init__(self, root):
		self.root = root
		self.root.title("Chef's Recipe Library")
		self.root.geometry("820x600")
		self.root.minsize(650, 450)
		(self.ROOTDATA / "images").mkdir(parents=True, exist_ok=True)
		self.categories = self.load_categories()
		preferences = self.ROOTDATA / "preferences.json"
		self.preferences = json.loads(preferences.read_text(encoding="utf-8")) if preferences.exists() else {}
		if not isinstance(self.preferences, dict):
			raise ValueError("Invalid recipe library preferences.")
		self.show_categories()

	def save_preferences(self, **updates):
		preferences = dict(self.preferences, **updates)
		try:
			self.replace_file(self.ROOTDATA / "preferences.json", json.dumps(preferences, ensure_ascii=True).encode("utf-8"))
		except OSError as error:
			messagebox.showerror("Could not save preferences", str(error), parent=self.root)
			return False
		self.preferences = preferences
		return True

	@staticmethod
	def sorted_tiles(entries, order):
		ordered = sorted(entries, key=lambda entry: entry[0].casefold(), reverse=order == "Reverse alphabetical")
		if order in ("Recently added", "Oldest added"):
			ordered.sort(key=lambda entry: entry[4], reverse=order == "Recently added")
		ordered.sort(key=lambda entry: not entry[3])
		return ordered

	def edit_all_recipes(self):
		dialog = tk.Toplevel(self.root)
		dialog.title("Edit All Recipes photo")
		dialog.transient(self.root)
		form = ttk.Frame(dialog, padding=16)
		form.pack(fill="both", expand=True)
		photo = tk.StringVar(master=dialog, value=self.preferences.get("all_photo") or "")
		ttk.Label(form, textvariable=photo).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))

		def browse():
			filename = self.browse_image(dialog)
			if filename:
				photo.set(filename)

		ttk.Button(form, text="Browse…", command=browse).grid(row=1, column=0, sticky="w")
		ttk.Button(form, text="Use blank square", command=lambda: photo.set("")).grid(row=1, column=1, sticky="w", padx=8)

		def save():
			if self.save_preferences(all_photo=photo.get()):
				dialog.destroy()
				self.show_recipes()

		ttk.Button(form, text="Cancel", command=dialog.destroy).grid(row=3, column=0)
		ttk.Button(form, text="Save", command=save).grid(row=3, column=1, sticky="e")
		dialog.grab_set()

	@classmethod
	def load_categories(cls):
		categories_file = cls.ROOTDATA / "categories.txt"
		images_dir = cls.ROOTDATA / "images"
		categories = []
		if not categories_file.exists():
			return categories
		with categories_file.open(encoding="utf-8", newline="") as file:
			for line_number, row in enumerate(csv.reader(file), start=1):
				if not row or not any(field.strip() for field in row):
					continue
				if len(row) != 2 or not row[0].strip():
					raise ValueError(f"Invalid category entry on line {line_number} of {categories_file}")
				name, image_name = (field.strip() for field in row)
				if not image_name:
					thumbnail = None
				elif image_name.startswith("emoji:"):
					thumbnail = image_name[len("emoji:"):]
				else:
					if Path(image_name).name != image_name:
						raise ValueError(f"Invalid thumbnail filename on line {line_number} of {categories_file}")
					thumbnail = images_dir / image_name
					if not thumbnail.is_file():
						raise FileNotFoundError(f"Category thumbnail not found: {thumbnail}")
				categories.append({
					"name": name,
					"thumbnail": thumbnail,
				})
		return categories

	@classmethod
	def load_image_files(cls):
		images_dir = cls.ROOTDATA / "images"
		if not images_dir.is_dir():
			raise FileNotFoundError(f"Image folder not found: {images_dir}")
		return sorted(
			(
				image_path for image_path in images_dir.iterdir()
				if image_path.is_file() and image_path.suffix.casefold() in cls.IMAGE_EXTENSIONS
			),
			key=lambda image_path: image_path.name.casefold(),
		)

	@classmethod
	def load_recipe_file(cls, recipe_file):
		content = recipe_file.read_text(encoding="utf-8")
		header, separator, sections = content.partition("\n\nIngredients:\n")
		if not separator:
			raise ValueError(f"Invalid recipe file: {recipe_file}")
		ingredients, separator, steps = sections.partition("\n\nSteps:\n")
		if not separator:
			raise ValueError(f"Invalid recipe file: {recipe_file}")

		header_lines = header.splitlines()
		added = None
		if header_lines and header_lines[-1].startswith("Added: "):
			added = int(header_lines.pop()[len("Added: "):])
		if (len(header_lines) not in (3, 4) or not header_lines[0].startswith("Recipe: ")
				or not header_lines[2].startswith("Thumbnail: ")):
			raise ValueError(f"Invalid recipe file header: {recipe_file}")

		name = header_lines[0][len("Recipe: "):]
		category_line = header_lines[1]
		if category_line.startswith("Category: "):
			categories = [category_line[len("Category: "):]]
		elif category_line.startswith("Categories: "):
			categories = json.loads(category_line[len("Categories: "):])
		else:
			raise ValueError(f"Missing recipe categories: {recipe_file}")
		image_name = header_lines[2][len("Thumbnail: "):]
		if (not name or Path(image_name).name != image_name
				or not isinstance(categories, list)
				or any(not isinstance(item, str) or not item for item in categories)):
			raise ValueError(f"Invalid recipe file header: {recipe_file}")
		yield_info = None
		if len(header_lines) == 4:
			prefix = "Yield: "
			if not header_lines[3].startswith(prefix):
				raise ValueError(f"Invalid recipe yield: {recipe_file}")
			yield_info = json.loads(header_lines[3][len(prefix):])
			if (not isinstance(yield_info, list) or len(yield_info) != 2
					or not all(isinstance(item, str) and item.strip() for item in yield_info)):
				raise ValueError(f"Invalid recipe yield: {recipe_file}")
			cls.positive_yield(yield_info[0])
		image_path = cls.ROOTDATA / "images" / image_name if image_name else None
		if image_path is not None and not image_path.is_file():
			raise FileNotFoundError(f"Recipe thumbnail not found: {image_path}")
		return {
			"name": name,
			"categories": categories,
			"file": recipe_file,
			"image": image_path,
			"ingredients": ingredients,
			"steps": steps.rstrip("\n"),
			"yield": yield_info,
			"added": added if added is not None else recipe_file.stat().st_mtime_ns,
		}

	@classmethod
	def load_category_recipes(cls, category_name=None):
		recipes_dir = cls.ROOTDATA / "recipes"
		if not recipes_dir.exists():
			return []
		if not recipes_dir.is_dir():
			raise NotADirectoryError(f"Recipe folder is not a directory: {recipes_dir}")
		recipes = []
		for recipe_file in sorted(recipes_dir.glob("*.txt"), key=lambda path: path.name.casefold()):
			recipe = cls.load_recipe_file(recipe_file)
			if category_name is None or any(
				name.casefold() == category_name.casefold() for name in recipe["categories"]
			):
				recipes.append(recipe)
		return recipes

	@staticmethod
	def replace_file(path, content):
		with NamedTemporaryFile(mode="wb", dir=path.parent, delete=False) as temporary:
			staged = Path(temporary.name)
			try:
				temporary.write(content)
				temporary.close()
				os.replace(staged, path)
			finally:
				temporary.close()
				staged.unlink(missing_ok=True)

	def save_categories(self, categories=None):
		categories_file = self.ROOTDATA / "categories.txt"
		try:
			rows = StringIO(newline="")
			writer = csv.writer(rows)
			for category in self.categories if categories is None else categories:
				thumbnail = category["thumbnail"]
				thumbnail_value = (
					thumbnail.name if isinstance(thumbnail, Path) else f"emoji:{thumbnail}" if thumbnail else ""
				)
				writer.writerow((category["name"], thumbnail_value))
			self.replace_file(categories_file, rows.getvalue().encode("utf-8"))
		except OSError as error:
			messagebox.showerror(
				"Could not save categories",
				f"Category changes were not saved: {error}",
				parent=self.root,
			)
			return False
		return True

	def clear(self):
		for child in self.root.winfo_children():
			child.destroy()

	def header(self, title, back=None, action=None):
		bar = ttk.Frame(self.root, padding=(18, 14))
		bar.pack(fill="x")
		bar.columnconfigure(0, weight=1, uniform="header_sides")
		bar.columnconfigure(2, weight=1, uniform="header_sides")
		if back:
			ttk.Button(bar, text="← Back", command=back).grid(row=0, column=0, sticky="w")
		if action:
			label, command = action
			ttk.Button(bar, text=label, command=command).grid(row=0, column=2, sticky="e")
		ttk.Label(bar, text=title, font=("TkDefaultFont", 20, "bold"), justify="center").grid(
			row=0, column=1, padx=12
		)

	def show_categories(self):
		self.clear()
		self.header("Chef's Recipe Library")
		footer = ttk.Frame(self.root, padding=18)
		footer.pack(side="bottom", fill="x")
		ttk.Button(footer, text="＋ Add category", command=self.add_category).pack(side="left")
		ttk.Button(footer, text="＋ Add recipe", command=self.recipe_form).pack(side="right")

		favorites = self.preferences.get("favorite_categories", [])
		filename = self.preferences.get("all_photo")
		all_photo = self.ROOTDATA / "images" / filename if filename else None
		if all_photo and not all_photo.is_file():
			all_photo = None
		self.searchable_tiles("categories", [
			(category["name"], category["thumbnail"], lambda item=category: self.show_recipes(item),
			 category["name"].casefold() in favorites, index)
			for index, category in enumerate(self.categories)
		], "No categories yet. Add one to get started.",
			pinned=("All Recipes", all_photo, self.show_recipes, False, 0),
			order=self.preferences.get("category_order", "Alphabetical"),
			save_order=lambda value: self.save_preferences(category_order=value))

	def searchable_tiles(self, kind, entries, empty_text, *, order, save_order, pinned=None):
		search = ttk.Frame(self.root, padding=(18, 8, 18, 0))
		search.pack(fill="x")
		ttk.Label(search, text=f"Search {kind}").pack(side="left", padx=(0, 8))
		query = tk.StringVar(master=search)
		field = ttk.Entry(search, textvariable=query)
		field.pack(side="left", fill="x", expand=True)
		sort = ttk.Combobox(search, values=self.SORT_OPTIONS, state="readonly", width=21)
		sort.set(order)
		sort.pack(side="right", padx=(10, 0))
		ttk.Label(search, text="Sort").pack(side="right", padx=(12, 0))
		body, canvas = self.scrollable_list()

		def refresh(*_):
			term = query.get().strip().casefold()
			matches = self.sorted_tiles([entry for entry in entries if term in entry[0].casefold()], order)
			for child in body.winfo_children():
				child.destroy()
			has_matches = bool(matches)
			if pinned or matches:
				grid = ttk.Frame(body)
				grid.pack(fill="x")
				if pinned:
					favorites = sum(entry[3] for entry in matches)
					matches = [*matches[:favorites], pinned, *matches[favorites:]]
				self.tile_grid(grid, matches)
			if not has_matches:
				message = f"No matching {kind}." if term else empty_text
				ttk.Label(body, text=message).pack(pady=25)
			canvas.yview_moveto(0)

		def change_sort(_event):
			nonlocal order
			selected = sort.get()
			if save_order(selected):
				order = selected
				refresh()
			else:
				sort.set(order)

		sort.bind("<<ComboboxSelected>>", change_sort)
		query.trace_add("write", refresh)
		field.bind("<Escape>", lambda _event: query.set(""))
		refresh()
		return canvas

	def tile_grid(self, body, entries):
		thumbnail_size = 112
		tiles = []
		for name, thumbnail, command, favorite, _added in entries:
			options = {}
			if isinstance(thumbnail, Path):
				with Image.open(thumbnail) as image:
					square = ImageOps.fit(ImageOps.exif_transpose(image), (thumbnail_size, thumbnail_size))
				photo = ImageTk.PhotoImage(square, master=body)
				options.update(image=photo, compound="top")
			elif thumbnail is None:
				photo = self.blank_thumbnail(body, thumbnail_size)
				options.update(image=photo, compound="top")
			else:
				photo = None
				name = f"{thumbnail or '📷'}\n{name}"
			border = tk.Frame(body, background=self.PIN_GOLD) if favorite else ttk.Frame(body)
			tile = tk.Button(
				border, text=name, command=command, wraplength=136, justify="center",
				anchor="n" if photo else "center", padx=8, pady=8, **options,
			)
			tile.photo = photo
			tile.pack(fill="both", expand=True, padx=3, pady=3)
			tiles.append(border)

		columns = 0

		def layout(event):
			nonlocal columns
			new_columns = min(len(tiles), max(1, event.width // 172))
			if new_columns == columns:
				return
			for column in range(columns):
				body.columnconfigure(column, minsize=0, weight=0)
			for column in range(new_columns):
				body.columnconfigure(column, minsize=172)
			for index, tile in enumerate(tiles):
				row, column = divmod(index, new_columns)
				body.rowconfigure(row, minsize=176)
				tile.grid(row=row, column=column, sticky="nsew", padx=6, pady=6)
			for row in range((len(tiles) + new_columns - 1) // new_columns, body.grid_size()[1]):
				body.rowconfigure(row, minsize=0)
			columns = new_columns

		body.bind("<Configure>", layout, add="+")

	def scrollable_list(self):
		viewport = ttk.Frame(self.root, padding=(18, 8))
		viewport.pack(fill="both", expand=True)
		canvas = tk.Canvas(viewport, highlightthickness=0)
		scrollbar = ttk.Scrollbar(viewport, orient="vertical", command=canvas.yview)
		canvas.configure(yscrollcommand=scrollbar.set)
		scrollbar.pack(side="right", fill="y")
		canvas.pack(side="left", fill="both", expand=True)
		body = ttk.Frame(canvas)
		window = canvas.create_window((0, 0), window=body, anchor="nw")
		body.bind("<Configure>", lambda _event: canvas.configure(scrollregion=canvas.bbox(window)))
		canvas.bind("<Configure>", lambda event: canvas.itemconfigure(window, width=event.width))

		return body, canvas

	@staticmethod
	def blank_thumbnail(parent, size):
		return ImageTk.PhotoImage(Image.new("RGB", (size, size), "#f1eee8"), master=parent)

	def thumbnail(self, parent, value, size=70):
		if value is None:
			photo = self.blank_thumbnail(parent, size)
			label = ttk.Label(parent, image=photo)
			label.image = photo
			return label
		if isinstance(value, Path):
			with Image.open(value) as image:
				image.thumbnail((size, size))
				photo = ImageTk.PhotoImage(image.copy())
			label = tk.Label(parent, image=photo, bg="#f1eee8", relief="flat")
			label.image = photo
			return label
		return tk.Label(parent, text=value or "📷", width=max(4, size // 9), height=2,
						font=("TkDefaultFont", max(14, size // 3)), bg="#f1eee8", relief="flat")

	def browse_image(self, parent):
		pictures = Path.home() / "Pictures"
		selected = filedialog.askopenfilename(
			parent=parent,
			title="Choose a photo",
			initialdir=pictures if pictures.is_dir() else Path.home(),
			filetypes=[("Image files", tuple(f"*{ext}" for ext in self.IMAGE_EXTENSIONS))],
		)
		if not selected:
			return None

		source = Path(selected)
		suffix = source.suffix.lower()
		try:
			if suffix not in self.IMAGE_EXTENSIONS:
				raise ValueError("Choose a BMP, GIF, JPEG, PNG, or WebP image.")
			image_bytes = source.read_bytes()
			with Image.open(BytesIO(image_bytes)) as image:
				image.load()
			images_dir = self.ROOTDATA / "images"
			if source.parent.resolve() == images_dir.resolve():
				return source.name
			# Identical imports reuse the same file and different photos keep separate copies.
			digest = hashlib.sha256(image_bytes).hexdigest()
			destination = images_dir / f"photo-{digest}{suffix}"
			if not destination.exists():
				destination.write_bytes(image_bytes)
			return destination.name
		except (OSError, ValueError, Image.DecompressionBombError) as error:
			messagebox.showerror("Could not import photo", str(error), parent=parent)
			return None

	def ask_category_details(self, title, category=None):
		dialog = tk.Toplevel(self.root)
		dialog.title(title)
		dialog.transient(self.root)
		dialog.resizable(False, False)

		form = ttk.Frame(dialog, padding=16)
		form.pack(fill="both", expand=True)
		ttk.Label(form, text="Category name").grid(row=0, column=0, sticky="w", pady=5)
		name_entry = ttk.Entry(form, width=32)
		name_entry.grid(row=0, column=1, sticky="ew", pady=5)
		if category:
			name_entry.insert(0, category["name"])

		ttk.Label(form, text="Thumbnail image (optional)").grid(
			row=1, column=0, sticky="w", pady=5
		)
		image_entry = ttk.Entry(form, width=32)
		image_entry.grid(row=1, column=1, sticky="ew", pady=5)
		if category and category["thumbnail"] is not None:
			thumbnail = category["thumbnail"]
			image_entry.insert(0, thumbnail.name if isinstance(thumbnail, Path) else f"emoji:{thumbnail}")

		def browse():
			filename = self.browse_image(dialog)
			if filename:
				image_entry.delete(0, "end")
				image_entry.insert(0, filename)

		ttk.Button(form, text="Browse…", command=browse).grid(row=1, column=2, padx=(8, 0))

		if category:
			key = category["name"].casefold()
			favorite = tk.BooleanVar(master=dialog, value=key in self.preferences.get("favorite_categories", []))
			pin_border = tk.Frame(form, background=self.PIN_GOLD, padx=3, pady=3)
			pin_border.grid(row=2, column=1, sticky="w", pady=(4, 0))
			ttk.Checkbutton(pin_border, text="Pin category", variable=favorite).pack()

		error_label = ttk.Label(form, foreground="#b00020")
		error_label.grid(row=3, column=0, columnspan=2, sticky="w", pady=(5, 0))
		result = []

		def finish(name, thumbnail):
			settings = (favorite.get(),) if category else ()
			result.append((name, thumbnail, *settings))
			dialog.destroy()

		def submit():
			name = name_entry.get().strip()
			image_name = image_entry.get().strip()
			if not name:
				error_label.configure(text="Enter a category name.")
				return
			if name.casefold() == "all recipes" and (not category or category["name"].casefold() != "all recipes"):
				error_label.configure(text="All Recipes is a built-in view.")
				return
			if any(
				item is not category and item["name"].casefold() == name.casefold()
				for item in self.categories
			):
				error_label.configure(text="That category already exists.")
				return
			if category and isinstance(category["thumbnail"], str) and image_name == f"emoji:{category['thumbnail']}":
				finish(name, category["thumbnail"])
				return
			if not image_name:
				finish(name, None)
				return
			if Path(image_name).name != image_name:
				error_label.configure(text="Enter an image filename, not a path.")
				return
			image_path = self.ROOTDATA / "images" / image_name
			if not image_path.is_file():
				error_label.configure(text=f"Image not found: {image_name}")
				return
			finish(name, image_path)

		actions = ttk.Frame(form)
		actions.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(12, 0))
		ttk.Button(actions, text="Cancel", command=dialog.destroy).pack(side="right")
		ttk.Button(actions, text="Save", command=submit).pack(side="right", padx=(0, 8))
		if category:
			ttk.Button(
				actions, text="Remove category", command=lambda: self.remove_category(category, dialog)
			).pack(side="left", padx=(0, 12))
		form.columnconfigure(1, weight=1)
		dialog.bind("<Return>", lambda _event: submit())
		dialog.grab_set()
		name_entry.focus_set()
		self.root.wait_window(dialog)
		return result[0] if result else None

	def add_category(self):
		details = self.ask_category_details("Add category")
		if details is None:
			return
		name, image_path = details
		category = {"name": name, "thumbnail": image_path}
		self.categories.append(category)
		if not self.save_categories():
			self.categories.remove(category)
			return
		self.show_categories()

	def edit_category(self, category):
		details = self.ask_category_details("Edit category", category)
		if details is None:
			return
		name, image_path, favorite = details
		updated = dict(category, name=name, thumbnail=image_path)
		categories = self.categories.copy()
		index = categories.index(category)
		categories[index] = updated
		if self.save_category_change(category["name"], name, categories):
			self.categories = categories
			old_key, key = category["name"].casefold(), name.casefold()
			favorites = set(self.preferences.get("favorite_categories", []))
			favorites.discard(old_key)
			if favorite:
				favorites.add(key)
			orders = self.preferences.get("recipe_sort", {}).copy()
			if old_key != key and old_key in orders:
				orders[key] = orders.pop(old_key)
			self.save_preferences(favorite_categories=sorted(favorites), recipe_sort=orders)
			self.show_recipes(updated)

	def remove_category(self, category, dialog=None):
		name = category["name"]
		parent = dialog if dialog else self.root
		if not messagebox.askyesno(
			"Remove category", f"Remove {name}? Its recipes will still be available in All Recipes.",
			parent=parent,
		):
			return

		categories = self.categories.copy()
		categories.remove(category)
		if self.save_category_change(name, None, categories, parent):
			self.categories = categories
			key = name.casefold()
			favorites = [item for item in self.preferences.get("favorite_categories", []) if item != key]
			orders = self.preferences.get("recipe_sort", {}).copy()
			orders.pop(key, None)
			self.save_preferences(favorite_categories=favorites, recipe_sort=orders)
			if dialog:
				dialog.destroy()
			self.show_categories()

	def save_category_change(self, old_name, new_name, categories, parent=None):
		if old_name == new_name:
			return self.save_categories(categories)

		old_key = old_name.casefold()
		new_key = new_name.casefold() if new_name is not None else None
		changed_files = []
		try:
			for recipe in self.load_category_recipes(old_name):
				updated_names = []
				for name in recipe["categories"]:
					key = name.casefold()
					if key == old_key or key == new_key:
						if new_name is not None and new_name not in updated_names:
							updated_names.append(new_name)
					else:
						updated_names.append(name)

				path = recipe["file"]
				original = path.read_bytes()
				lines = original.splitlines(keepends=True)
				ending = b"\r\n" if lines[1].endswith(b"\r\n") else b"\n"
				lines[1] = f"Categories: {json.dumps(updated_names)}".encode("utf-8") + ending
				header_end = next(index for index, line in enumerate(lines) if not line.strip())
				if not lines[header_end - 1].startswith(b"Added: "):
					lines.insert(header_end, f"Added: {recipe['added']}".encode("ascii") + ending)
				self.replace_file(path, b"".join(lines))
				changed_files.append((path, original))

			if self.save_categories(categories):
				return True
		except (OSError, ValueError) as error:
			messagebox.showerror("Could not update category", str(error), parent=parent or self.root)

		for path, original in reversed(changed_files):
			try:
				self.replace_file(path, original)
			except OSError as error:
				messagebox.showerror("Could not restore recipe categories", str(error), parent=parent or self.root)
		return False

	def show_recipes(self, category=None):
		try:
			recipes = self.load_category_recipes(category["name"] if category else None)
		except (OSError, ValueError) as error:
			messagebox.showerror("Could not load recipes", str(error), parent=self.root)
			return

		self.clear()
		edit = ("Edit category", lambda: self.edit_category(category)) if category else ("Edit photo", self.edit_all_recipes)
		self.header(category["name"].title() if category else "All Recipes", self.show_categories, action=edit)
		ttk.Button(self.root, text="＋ Add recipe", command=lambda: self.recipe_form(
			category, return_to=lambda: self.show_recipes(category)
		), padding=8).pack(side="bottom", anchor="e", padx=20, pady=16)
		empty_text = "No recipes in this category yet." if category else "No recipes yet."
		favorites = self.preferences.get("favorite_recipes", [])
		key = category["name"].casefold() if category else None
		order = (self.preferences.get("recipe_sort", {}).get(key, "Alphabetical")
		         if category else self.preferences.get("all_sort", "Alphabetical"))

		def save_order(value):
			if key is None:
				return self.save_preferences(all_sort=value)
			orders = self.preferences.get("recipe_sort", {}).copy()
			orders[key] = value
			return self.save_preferences(recipe_sort=orders)

		self.searchable_tiles("recipes", [
			(recipe["name"], recipe["image"], lambda item=recipe: self.show_recipe(category, item),
			 recipe["file"].name in favorites, recipe["added"])
			for recipe in recipes
		], empty_text, order=order, save_order=save_order)

	def delete_recipe(self, category, recipe, return_to=None):
		if not messagebox.askyesno("Delete recipe", f"Delete {recipe['name']} from All Recipes and every category?", parent=self.root):
			return

		try:
			recipe["file"].unlink(missing_ok=True)
		except OSError as error:
			messagebox.showerror("Could not delete recipe", str(error), parent=self.root)
			return

		if return_to:
			return_to()
		else:
			self.show_recipes(category)

	@staticmethod
	def is_valid_recipe_name(title):
		invalid_characters = '<>:"/\\|?*'
		reserved_names = {"CON", "PRN", "AUX", "NUL"}
		reserved_names.update(f"COM{number}" for number in range(1, 10))
		reserved_names.update(f"LPT{number}" for number in range(1, 10))
		return not (
			title in {".", ".."}
			or Path(title).name != title
			or any(character in title for character in invalid_characters)
			or title.endswith(".")
			or title.split(".", 1)[0].upper() in reserved_names
		)

	def write_recipe_file(self, recipe, original=None):
		title = recipe["name"]
		if not self.is_valid_recipe_name(title):
			messagebox.showerror(
				"Invalid recipe name",
				"Use a recipe name that is valid as a filename.",
				parent=self.root,
			)
			return False

		image_value = recipe.get("image")
		image_name = image_value.name if isinstance(image_value, Path) else image_value or ""
		if Path(image_name).name != image_name:
			messagebox.showerror(
				"Invalid recipe image",
				"Choose an image from the images folder.",
				parent=self.root,
			)
			return False
		image_path = self.ROOTDATA / "images" / image_name
		if image_name and not image_path.is_file():
			messagebox.showerror(
				"Recipe image not found",
				f"Image not found: {image_name}",
				parent=self.root,
			)
			return False

		recipes_dir = self.ROOTDATA / "recipes"
		yield_header = f"Yield: {json.dumps(recipe['yield'])}\n" if recipe.get("yield") else ""
		added = original["added"] if original else time_ns()
		content = (
			f"Recipe: {title}\n"
			f"Categories: {json.dumps(recipe['categories'], ensure_ascii=False)}\n"
			f"Thumbnail: {image_name}\n{yield_header}Added: {added}\n\n"
			f"Ingredients:\n{recipe['ingredients']}\n\n"
			f"Steps:\n{recipe['steps']}\n"
		)
		try:
			recipes_dir.mkdir(parents=True, exist_ok=True)
			if original and self.load_recipe_file(original["file"]) != original:
				raise ValueError("This recipe changed. Reopen it before saving.")
			for other in self.load_category_recipes():
				if original and other["file"] == original["file"]:
					continue
				if other["name"].casefold() == title.casefold():
					raise ValueError("A recipe with that name already exists.")

			# Links use the filename as a stable ID. Never reuse an old title-based filename.
			recipe_file = original["file"] if original else recipes_dir / f"{uuid4().hex}.txt"

			if original:
				self.replace_file(recipe_file, content.encode("utf-8"))
			else:
				file = recipe_file.open("x", encoding="utf-8")
				try:
					with file:
						file.write(content)
				except OSError:
					recipe_file.unlink(missing_ok=True)
					raise

		except (OSError, ValueError) as error:
			messagebox.showerror("Could not save recipe", str(error), parent=self.root)
			return False
		return True

	def insert_recipe_link(self, editor, current_recipe):
		try:
			recipes = self.load_category_recipes()
		except (OSError, ValueError) as error:
			messagebox.showerror("Could not load recipes", str(error), parent=self.root)
			return
		choices = sorted(
			(recipe for recipe in recipes if not current_recipe or recipe["file"] != current_recipe["file"]),
			key=lambda recipe: recipe["name"].casefold(),
		)
		if not choices:
			messagebox.showinfo("No recipes to link", "Save another recipe before linking to it.", parent=self.root)
			return

		dialog = tk.Toplevel(self.root)
		dialog.title("Insert recipe link")
		dialog.transient(self.root)
		body = ttk.Frame(dialog, padding=16)
		body.pack(fill="both", expand=True)
		items = tk.Listbox(body, width=42, height=min(len(choices), 12), exportselection=False)
		scrollbar = ttk.Scrollbar(body, orient="vertical", command=items.yview)
		items.configure(yscrollcommand=scrollbar.set)
		scrollbar.pack(side="right", fill="y")
		items.pack(side="left", fill="both", expand=True)
		for recipe in choices:
			items.insert("end", recipe["name"])
		items.selection_set(0)

		def insert(_event=None):
			selected = items.curselection()
			if selected:
				recipe = choices[selected[0]]
				filename = quote(recipe["file"].name, safe="")
				label = quote(recipe["name"], safe=" ")
				editor.insert("insert", f"[[recipe:{filename}|{label}]]")
				dialog.destroy()
				editor.focus_set()
				editor.see("insert")

		actions = ttk.Frame(dialog, padding=(16, 0, 16, 16))
		actions.pack(fill="x")
		ttk.Button(actions, text="Insert link", command=insert).pack(side="right")
		ttk.Button(actions, text="Cancel", command=dialog.destroy).pack(side="right", padx=(0, 8))
		items.bind("<Double-Button-1>", insert)
		dialog.bind("<Return>", insert)
		dialog.bind("<Escape>", lambda _event: dialog.destroy())
		dialog.grab_set()
		items.focus_set()

	@staticmethod
	def parse_measurement(value):
		value = value.strip()
		if len(value) > 32 or not re.fullmatch(r"(?:(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)|(?:[0-9]+ +)?[0-9]+/[0-9]+)", value):
			raise ValueError("Enter an amount like 2, 0.5, 1/2, or 1 1/2.")
		return sum(map(Fraction, value.split()), Fraction(0))

	@classmethod
	def positive_yield(cls, value):
		try:
			amount = cls.parse_measurement(value)
		except ZeroDivisionError as error:
			raise ValueError("A fraction denominator must be greater than zero.") from error
		if amount <= 0:
			raise ValueError("Yield must be greater than zero.")
		return amount

	@staticmethod
	def scaled_amount(amount):
		whole, remainder = divmod(amount.numerator, amount.denominator)
		if not remainder:
			return str(whole)
		if amount.denominator in (2, 3, 4, 8, 16):
			fraction = f"{remainder}/{amount.denominator}"
			return f"{whole} {fraction}" if whole else fraction
		return f"{float(amount):.4g}"

	def ingredients_need_review(self, ingredients):
		for line in ingredients.splitlines():
			if not line.strip():
				continue
			measurements = [match for match in self.INLINE_TOKEN.finditer(line) if match[1] == "measure"]
			if not measurements:
				return True
			for match in measurements:
				if self.render_measurement(match[2], match[3])[1] is None:
					return True
			plain = self.INLINE_TOKEN.sub("", line)
			if re.search(r"\d|[¼½¾⅓⅔⅛]|\b(?:pinch|dash|handful|to taste|as needed)\b", plain, re.I):
				return True
		return False

	def measurement_equivalents(self, amount, unit):
		group, factor = self.MEASUREMENT_UNITS[unit]
		return [
			f"{format(float(amount * factor / target_factor), '.1f').removesuffix('.0')} {target}"
			for target, (target_group, target_factor) in self.MEASUREMENT_UNITS.items()
			if target_group == group and target != unit
		]

	def insert_measurement(self, editor):
		dialog = tk.Toplevel(self.root)
		dialog.title("Insert measurement")
		dialog.transient(self.root)
		form = ttk.Frame(dialog, padding=16)
		form.pack(fill="both", expand=True)
		ttk.Label(form, text="Amount").grid(row=0, column=0, sticky="w", padx=(0, 8))
		amount = ttk.Entry(form, width=16)
		amount.grid(row=0, column=1, sticky="ew")
		ttk.Label(form, text="Unit").grid(row=1, column=0, sticky="w", pady=8)
		unit = ttk.Combobox(form, values=list(self.MEASUREMENT_UNITS), state="readonly", width=14)
		unit.grid(row=1, column=1, sticky="ew", pady=8)
		unit.set("cup")
		error = ttk.Label(form, foreground="#b00020")
		error.grid(row=2, column=0, columnspan=2, sticky="w")

		def insert(_event=None):
			value = amount.get().strip()
			try:
				self.parse_measurement(value)
			except (ValueError, ZeroDivisionError):
				error.configure(text="Enter a number like 0.5, 1/2, or 1 1/2.")
				return
			editor.insert("insert", f"[[measure:{value}|{unit.get()}]]")
			dialog.destroy()
			editor.focus_set()
			editor.see("insert")

		actions = ttk.Frame(form)
		actions.grid(row=3, column=0, columnspan=2, sticky="e", pady=(12, 0))
		ttk.Button(actions, text="Cancel", command=dialog.destroy).pack(side="left", padx=(0, 8))
		ttk.Button(actions, text="Insert", command=insert).pack(side="left")
		dialog.bind("<Return>", insert)
		dialog.bind("<Escape>", lambda _event: dialog.destroy())
		dialog.grab_set()
		amount.focus_set()

	def recipe_form(self, category=None, recipe=None, return_to=None, detail_back=None):
		try:
			image_files = self.load_image_files()
		except OSError as error:
			messagebox.showerror("Could not load images", str(error), parent=self.root)
			return
		editing = recipe is not None
		if editing:
			back = lambda: self.show_recipe(category, recipe, back=detail_back)
		else:
			back = return_to or (lambda: self.show_recipes(category) if category else self.show_categories())
		self.clear()
		self.header("Edit recipe" if editing else "Add recipe", back)
		form = ttk.Frame(self.root, padding=20)
		form.pack(fill="both", expand=True)
		ttk.Label(form, text="Recipe name").grid(row=0, column=0, sticky="w", pady=5)
		name = ttk.Entry(form)
		name.grid(row=0, column=1, sticky="ew", pady=5)
		if recipe:
			name.insert(0, recipe["name"])

		ttk.Label(form, text="Categories").grid(row=1, column=0, sticky="nw", pady=5)
		assigned = recipe["categories"] if editing else [category["name"]] if category else []
		selected_names = {name.casefold() for name in assigned}
		option_names = {item["name"].casefold(): item["name"] for item in self.categories}

		category_field = ttk.Frame(form)
		category_field.grid(row=1, column=1, sticky="ew", pady=5)
		ttk.Label(category_field, text="Click categories to select or deselect.").pack(anchor="w")
		category_list = tk.Listbox(category_field, selectmode=tk.MULTIPLE, exportselection=False, height=4)
		scrollbar = ttk.Scrollbar(category_field, orient="vertical", command=category_list.yview)
		category_list.configure(yscrollcommand=scrollbar.set)
		scrollbar.pack(side="right", fill="y")
		category_list.pack(side="left", fill="x", expand=True)
		category_names = list(option_names.values())
		for index, category_name in enumerate(category_names):
			category_list.insert("end", category_name)
			if category_name.casefold() in selected_names:
				category_list.selection_set(index)

		no_photo = "No photo"
		image_names = [no_photo, *(image_path.name for image_path in image_files)]
		selected_image = recipe["image"].name if editing and recipe["image"] else no_photo
		image = tk.StringVar(value=selected_image)
		ttk.Label(form, text="Thumbnail image (optional)").grid(row=2, column=0, sticky="w", pady=5)
		image_choices = ttk.Combobox(
			form,
			textvariable=image,
			state="readonly",
			values=image_names,
		)
		image_choices.grid(row=2, column=1, sticky="ew", pady=5)

		def browse():
			filename = self.browse_image(self.root)
			if filename:
				if filename not in image_names:
					image_names.append(filename)
					image_choices.configure(values=image_names)
				image.set(filename)

		ttk.Button(form, text="Browse…", command=browse).grid(row=2, column=2, padx=(8, 0))

		ttk.Label(form, text="Ingredients (one per line)").grid(row=3, column=0, sticky="nw", pady=5)
		ingredients = tk.Text(form, height=7, wrap="word")
		ingredients.grid(row=3, column=1, sticky="nsew", pady=5)
		ttk.Label(form, text="Steps (one per line)").grid(row=4, column=0, sticky="nw", pady=5)
		steps = tk.Text(form, height=9, wrap="word")
		steps.grid(row=4, column=1, sticky="nsew", pady=5)
		for row, editor in ((3, ingredients), (4, steps)):
			tools = ttk.Frame(form)
			tools.grid(row=row, column=2, sticky="nw", padx=(8, 0), pady=5)
			ttk.Button(
				tools, text="Insert recipe link…",
				command=lambda field=editor: self.insert_recipe_link(field, recipe),
			).pack(fill="x")
			if editor is ingredients:
				ttk.Button(tools, text="Insert measurement…", command=lambda: self.insert_measurement(ingredients)).pack(
					fill="x", pady=(5, 0)
				)

		if recipe:
			ingredients.insert("1.0", recipe["ingredients"])
			steps.insert("1.0", recipe["steps"])
		form.columnconfigure(1, weight=1)
		form.rowconfigure(3, weight=1)
		form.rowconfigure(4, weight=2)

		ttk.Label(form, text="Recipe yield (optional)").grid(row=5, column=0, sticky="w", pady=5)
		yield_fields = ttk.Frame(form)
		yield_fields.grid(row=5, column=1, columnspan=2, sticky="w")
		yield_amount = ttk.Entry(yield_fields, width=9)
		yield_amount.pack(side="left")
		yield_unit = ttk.Entry(yield_fields, width=18)
		yield_unit.pack(side="left", padx=(6, 8))
		ttk.Label(yield_fields, text="e.g. 1 cup or 4 servings").pack(side="left")
		if recipe and recipe.get("yield"):
			amount, unit = recipe["yield"]
			yield_amount.insert(0, amount)
			yield_unit.insert(0, unit)

		def save():
			title = name.get().strip()
			if not title:
				messagebox.showerror("Name required", "Enter a recipe name.", parent=self.root)
				return
			image_path = None if image.get() == no_photo else self.ROOTDATA / "images" / image.get()
			if image_path is not None and (image.get() not in image_names or not image_path.is_file()):
				messagebox.showerror("Photo unavailable", "Choose an available photo or select No photo.", parent=self.root)
				return
			amount, unit = yield_amount.get().strip(), yield_unit.get().strip()
			yield_info = None
			if amount or unit:
				try:
					self.positive_yield(amount)
					if not unit:
						raise ValueError("Enter a yield unit like cups or servings.")
				except (ValueError, ZeroDivisionError) as error:
					messagebox.showerror("Invalid recipe yield", str(error), parent=self.root)
					return
				yield_info = [amount, unit]
			updated_recipe = {
				"yield": yield_info,
				"name": title,
				"categories": [category_names[index] for index in category_list.curselection()],
				"image": image_path,
				"ingredients": ingredients.get("1.0", "end-1c").strip(),
				"steps": steps.get("1.0", "end-1c").strip(),
			}
			if self.write_recipe_file(updated_recipe, original=recipe):
				if editing:
					self.show_recipe(category, self.load_recipe_file(recipe["file"]), back=detail_back)
				elif return_to:
					return_to()
				else:
					self.show_recipes(category)

		actions = ttk.Frame(self.root, padding=(20, 0, 20, 18))
		actions.pack(side="bottom", fill="x", before=form)
		ttk.Button(actions, text="Save" if editing else "Add", command=save).pack(
			side="right", padx=(8, 0)
		)
		ttk.Button(actions, text="Cancel", command=back).pack(side="right")
		if editing:
			ttk.Button(actions, text="Delete recipe", command=lambda: self.delete_recipe(category, recipe, return_to=detail_back)).pack(side="left")
		name.focus_set()

	def show_recipe(self, category, recipe, back=None, target_yield=None):
		self.clear()
		self.header(
			recipe["name"], back or (lambda: self.show_recipes(category)),
			action=("Edit recipe", lambda: self.recipe_form(category, recipe, detail_back=back)),
		)
		favorites = set(self.preferences.get("favorite_recipes", []))
		key = recipe["file"].name

		def toggle_pin():
			if key in favorites:
				favorites.remove(key)
			else:
				favorites.add(key)
			if self.save_preferences(favorite_recipes=sorted(favorites)):
				pin.configure(text="Unpin recipe" if key in favorites else "Pin recipe")
			else:
				favorites.symmetric_difference_update({key})

		pin_border = tk.Frame(self.root, background=self.PIN_GOLD, padx=3, pady=3)
		pin_border.pack(anchor="e", padx=18, pady=(0, 4))
		pin = ttk.Button(pin_border, text="Unpin recipe" if key in favorites else "Pin recipe", command=toggle_pin)
		pin.pack()
		active_names = {item["name"].casefold() for item in self.categories}
		categories = ", ".join(name for name in recipe["categories"] if name.casefold() in active_names) or "None"
		ttk.Label(self.root, text=f"Categories: {categories}").pack(anchor="w", padx=20, pady=(0, 8))
		self.thumbnail(self.root, recipe.get("image"), 100).pack(fill="x", padx=20, pady=(0, 14))
		factor = Fraction(1)
		if recipe.get("yield"):
			original, unit = recipe["yield"]
			current = target_yield or original
			factor = self.positive_yield(current) / self.positive_yield(original)
			controls = ttk.Frame(self.root, padding=(20, 0, 20, 8))
			controls.pack(fill="x")
			ttk.Label(controls, text=f"Original yield: {original} {unit}").pack(side="left", padx=(0, 12))
			ttk.Label(controls, text="Make").pack(side="left")
			entry = ttk.Entry(controls, width=9)
			entry.insert(0, current)
			entry.pack(side="left", padx=5)
			ttk.Label(controls, text=unit).pack(side="left", padx=(0, 8))

			def scale(_event=None):
				value = entry.get().strip()
				try:
					self.positive_yield(value)
				except (ValueError, ZeroDivisionError) as error:
					messagebox.showerror("Invalid recipe yield", str(error), parent=self.root)
					return
				self.show_recipe(category, recipe, back=back, target_yield=value)

			ttk.Button(controls, text="Scale", command=scale).pack(side="left")
			entry.bind("<Return>", scale)
			if factor != 1:
				ttk.Button(controls, text="Reset", command=lambda: self.show_recipe(category, recipe, back=back)).pack(
					side="left", padx=(8, 0)
				)
				warning = "Cooking times and temperatures stay as written. Review pan size and whether to cook in batches."
				if self.ingredients_need_review(recipe["ingredients"]):
					warning = "Some ingredient amounts are plain text, such as a pinch or a typed quantity. Adjust those by hand. " + warning
				if any(match[1] == "recipe" for match in self.INLINE_TOKEN.finditer(recipe["ingredients"] + recipe["steps"])):
					warning += " Scale linked recipes separately."
				ttk.Label(self.root, text=warning, wraplength=560, justify="left").pack(anchor="w", padx=20, pady=(0, 8))
		else:
			ttk.Label(self.root, text="Set a recipe yield in Edit recipe to scale the ingredients.").pack(
				anchor="w", padx=20, pady=(0, 8)
			)

		split = ttk.Panedwindow(self.root, orient="horizontal")
		split.pack(fill="both", expand=True, padx=20, pady=(0, 20))
		left = ttk.LabelFrame(split, text="Ingredients", padding=12)
		right = ttk.LabelFrame(split, text="Steps", padding=12)
		split.add(left, weight=1)
		split.add(right, weight=2)
		def return_to_recipe():
			self.open_linked_recipe(category, recipe["file"], back, target_yield=target_yield)

		self.readonly_text(left, recipe.get("ingredients", ""), return_to_recipe, factor=factor)
		self.readonly_text(right, recipe.get("steps", ""), return_to_recipe, factor=factor)

	def open_linked_recipe(self, category, path, back, target_yield=None):
		try:
			recipe = self.load_recipe_file(path)
		except (OSError, ValueError):
			messagebox.showerror("Recipe unavailable", "This recipe could not be opened.", parent=self.root)
			if back:
				back()
			return
		self.show_recipe(category, recipe, back=back, target_yield=target_yield)

	def render_recipe_link(self, filename, label, return_to_recipe):
		filename, label = unquote(filename), unquote(label)
		if Path(filename).name == filename and Path(filename).suffix == ".txt":
			path = self.ROOTDATA / "recipes" / filename
			try:
				target = self.load_recipe_file(path)
			except (OSError, ValueError):
				pass
			else:
				return target["name"], lambda: self.open_linked_recipe(None, path, return_to_recipe)
		return f"{label or 'Recipe'} (unavailable)", None

	def render_measurement(self, value, unit, factor=Fraction(1)):
		label = f"{value} {unit}"
		try:
			amount = self.parse_measurement(value) * factor
			equivalents = self.measurement_equivalents(amount, unit)
		except (ValueError, ZeroDivisionError, KeyError):
			return label, None

		if factor != 1:
			label = f"{self.scaled_amount(amount)} {unit}"

		def show_equivalents():
			messagebox.showinfo(
				"Measurement conversions", f"{label} is approximately:\n\n" + "\n".join(equivalents),
				parent=self.root,
			)

		return label, show_equivalents

	def readonly_text(self, parent, value, return_to_recipe, factor=Fraction(1)):
		widget = tk.Text(parent, wrap="word", relief="flat", padx=5, pady=5)
		widget.pack(fill="both", expand=True)
		position = 0
		for index, match in enumerate(self.INLINE_TOKEN.finditer(value)):
			widget.insert("end", value[position:match.start()])
			kind, first, second = match.groups()
			if kind == "recipe":
				label, action = self.render_recipe_link(first, second, return_to_recipe)
			else:
				label, action = self.render_measurement(first, second, factor=factor)
			if action:
				tag = f"inline_link_{index}"
				widget.insert("end", label, tag)
				widget.tag_configure(tag, foreground="#1759a8", underline=True)
				widget.tag_bind(tag, "<Enter>", lambda _event: widget.configure(cursor="hand2"))
				widget.tag_bind(tag, "<Leave>", lambda _event: widget.configure(cursor=""))
				widget.tag_bind(tag, "<Button-1>", lambda _event, callback=action: callback())
			else:
				widget.insert("end", label)
			position = match.end()
		widget.insert("end", value[position:] if value else "—")
		widget.configure(state="disabled")


if __name__ == "__main__":
	root = tk.Tk()
	try:
		RecipeLibrary(root)
	except (OSError, ValueError) as error:
		root.withdraw()
		messagebox.showerror("Could not open recipe library", str(error), parent=root)
		root.destroy()
		raise SystemExit(1)
	root.mainloop()
