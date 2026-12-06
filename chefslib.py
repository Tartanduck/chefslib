import csv
import hashlib
import json
import os
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk


class RecipeLibrary:
	COLORS = ("#e9a598", "#e8c66a", "#8ab6a0", "#9baed0", "#c49bc9")
	IMAGE_EXTENSIONS = (".bmp", ".gif", ".jpeg", ".jpg", ".png", ".webp")
	ROOTDATA = Path(__file__).resolve().parent / "data"

	def __init__(self, root):
		self.root = root
		self.root.title("Chef's Recipe Library")
		self.root.geometry("820x600")
		self.root.minsize(650, 450)
		(self.ROOTDATA / "images").mkdir(parents=True, exist_ok=True)
		self.categories = self.load_categories()
		self.show_categories()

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
				if len(row) != 2 or not all(field.strip() for field in row):
					raise ValueError(f"Invalid category entry on line {line_number} of {categories_file}")
				name, image_name = (field.strip() for field in row)
				if image_name.startswith("emoji:"):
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
					"recipes": cls.load_category_recipes(name),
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
		if (len(header_lines) != 3 or not header_lines[0].startswith("Recipe: ")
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
		if (not name or not image_name or Path(image_name).name != image_name
				or not isinstance(categories, list)
				or any(not isinstance(item, str) or not item for item in categories)):
			raise ValueError(f"Invalid recipe file header: {recipe_file}")
		image_path = cls.ROOTDATA / "images" / image_name
		if not image_path.is_file():
			raise FileNotFoundError(f"Recipe thumbnail not found: {image_path}")
		return {
			"name": name,
			"categories": categories,
			"file": recipe_file,
			"image": image_path,
			"ingredients": ingredients,
			"steps": steps.rstrip("\n"),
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

	def save_categories(self):
		categories_file = self.ROOTDATA / "categories.txt"
		try:
			rows = StringIO(newline="")
			writer = csv.writer(rows)
			for category in self.categories:
				thumbnail = category["thumbnail"]
				thumbnail_value = (
					thumbnail.name if isinstance(thumbnail, Path) else f"emoji:{thumbnail or '📚'}"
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

	def header(self, title, back=None):
		bar = ttk.Frame(self.root, padding=(18, 14))
		bar.pack(fill="x")
		if back:
			ttk.Button(bar, text="← Back", command=back).pack(side="left", padx=(0, 12))
		ttk.Label(bar, text=title, font=("TkDefaultFont", 20, "bold")).pack(side="left")

	def show_categories(self, scroll_to_end=False):
		self.clear()
		self.header("Chef's Recipe Library")
		ttk.Button(self.root, text="All Recipes", command=self.show_recipes).pack(
			anchor="w", padx=18, pady=(0, 8)
		)
		ttk.Label(self.root, text="Recipe categories", padding=(20, 0)).pack(anchor="w")

		footer = ttk.Frame(self.root, padding=18)
		footer.pack(side="bottom", fill="x")
		ttk.Button(footer, text="＋ Add category", command=self.add_category).pack(side="left")
		ttk.Button(footer, text="＋ Add recipe", command=self.recipe_form).pack(side="right")

		body, canvas = self.scrollable_list()

		if not self.categories:
			ttk.Label(body, text="No categories yet. Add one to get started.").pack(pady=25)
		for category in self.categories:
			row = ttk.Frame(body, padding=9, relief="groove")
			row.pack(fill="x", pady=5)
			self.thumbnail(row, category["thumbnail"], 44).pack(side="left", padx=(0, 12))
			ttk.Button(row, text=category["name"].title(),
					   command=lambda c=category: self.show_recipes(c)).pack(side="left", fill="x", expand=True)
			ttk.Button(row, text="Edit", command=lambda c=category: self.edit_category(c)).pack(side="left", padx=4)
			ttk.Button(row, text="Remove", command=lambda c=category: self.remove_category(c)).pack(side="left")

		if scroll_to_end:
			canvas.update_idletasks()
			canvas.yview_moveto(1.0)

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

	def thumbnail(self, parent, value, size=70):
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

		ttk.Label(form, text="Thumbnail image").grid(
			row=1, column=0, sticky="w", pady=5
		)
		image_entry = ttk.Entry(form, width=32)
		image_entry.grid(row=1, column=1, sticky="ew", pady=5)
		if category and isinstance(category["thumbnail"], Path):
			image_entry.insert(0, category["thumbnail"].name)

		def browse():
			filename = self.browse_image(dialog)
			if filename:
				image_entry.delete(0, "end")
				image_entry.insert(0, filename)

		ttk.Button(form, text="Browse…", command=browse).grid(row=1, column=2, padx=(8, 0))

		error_label = ttk.Label(form, foreground="#b00020")
		error_label.grid(row=2, column=0, columnspan=2, sticky="w", pady=(5, 0))
		result = []

		def submit():
			name = name_entry.get().strip()
			image_name = image_entry.get().strip()
			if not name or not image_name:
				error_label.configure(text="Enter both a category name and an image name.")
				return
			if any(
				item is not category and item["name"].casefold() == name.casefold()
				for item in self.categories
			):
				error_label.configure(text="That category already exists.")
				return
			if Path(image_name).name != image_name:
				error_label.configure(text="Enter an image filename, not a path.")
				return
			image_path = self.ROOTDATA / "images" / image_name
			if not image_path.is_file():
				error_label.configure(text=f"Image not found: {image_name}")
				return
			result.append((name, image_path))
			dialog.destroy()

		actions = ttk.Frame(form)
		actions.grid(row=3, column=0, columnspan=2, sticky="e", pady=(12, 0))
		ttk.Button(actions, text="Cancel", command=dialog.destroy).pack(side="right")
		ttk.Button(actions, text="Save", command=submit).pack(side="right", padx=(0, 8))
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
		category = {"name": name, "thumbnail": image_path, "recipes": []}
		self.categories.append(category)
		if not self.save_categories():
			self.categories.remove(category)
			return
		self.show_categories(scroll_to_end=True)

	def edit_category(self, category):
		details = self.ask_category_details("Edit category", category)
		if details is None:
			return
		name, image_path = details
		current_name = category["name"]
		current_thumbnail = category["thumbnail"]
		category.update(name=name, thumbnail=image_path)
		if not self.save_categories():
			category.update(name=current_name, thumbnail=current_thumbnail)
			return
		self.show_categories()

	def remove_category(self, category):
		name = category["name"]
		if not messagebox.askyesno(
			"Remove category", f"Remove {name}? Its recipes will still be available in All Recipes.",
			parent=self.root,
		):
			return

		changed_files = []
		saved = False
		try:
			for recipe in self.load_category_recipes(name):
				path = recipe["file"]
				original = path.read_bytes()
				lines = original.splitlines(keepends=True)
				ending = b"\r\n" if lines[1].endswith(b"\r\n") else b"\n"
				remaining = [item for item in recipe["categories"] if item.casefold() != name.casefold()]
				lines[1] = f"Categories: {json.dumps(remaining)}".encode("utf-8") + ending
				self.replace_file(path, b"".join(lines))
				changed_files.append((path, original))

			index = self.categories.index(category)
			self.categories.pop(index)
			saved = self.save_categories()
			if not saved:
				self.categories.insert(index, category)
		except (OSError, ValueError) as error:
			messagebox.showerror("Could not remove category", str(error), parent=self.root)

		if saved:
			self.show_categories()
			return

		for path, original in reversed(changed_files):
			try:
				self.replace_file(path, original)
			except OSError as error:
				messagebox.showerror("Could not restore recipe categories", str(error), parent=self.root)

	def show_recipes(self, category=None):
		try:
			recipes = self.load_category_recipes(category["name"] if category else None)
		except (OSError, ValueError) as error:
			messagebox.showerror("Could not load recipes", str(error), parent=self.root)
			return

		if category:
			category["recipes"] = recipes
		self.clear()
		self.header(category["name"].title() if category else "All Recipes", self.show_categories)
		ttk.Button(self.root, text="＋ Add recipe", command=lambda: self.recipe_form(
			category, return_to=lambda: self.show_recipes(category)
		), padding=8).pack(side="bottom", anchor="e", padx=20, pady=16)
		body, _ = self.scrollable_list()
		if not recipes:
			text = "No recipes in this category yet." if category else "No recipes yet."
			ttk.Label(body, text=text).pack(pady=25)
		for recipe in recipes:
			row = ttk.Frame(body, padding=9, relief="groove")
			row.pack(fill="x", pady=5)
			self.thumbnail(row, recipe["image"], 50).pack(side="left", padx=(0, 12))
			ttk.Button(row, text=recipe["name"], command=lambda r=recipe: self.show_recipe(category, r)).pack(
				side="left", fill="x", expand=True
			)
			ttk.Button(row, text="Remove", command=lambda r=recipe: self.remove_recipe(category, r)).pack(
				side="right", padx=(8, 0)
			)
			ttk.Button(row, text="Edit", command=lambda r=recipe: self.recipe_form(category, r)).pack(
				side="right", padx=(8, 0)
			)

	def remove_recipe(self, category, recipe):
		if not messagebox.askyesno("Remove recipe", f"Delete {recipe['name']} from All Recipes and every category?", parent=self.root):
			return

		try:
			recipe["file"].unlink(missing_ok=True)
		except OSError as error:
			messagebox.showerror("Could not remove recipe", str(error), parent=self.root)
			return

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

		image_value = recipe["image"]
		image_name = image_value.name if isinstance(image_value, Path) else str(image_value)
		if Path(image_name).name != image_name:
			messagebox.showerror(
				"Invalid recipe image",
				"Choose an image from the images folder.",
				parent=self.root,
			)
			return False
		image_path = self.ROOTDATA / "images" / image_name
		if not image_path.is_file():
			messagebox.showerror(
				"Recipe image not found",
				f"Image not found: {image_name}",
				parent=self.root,
			)
			return False

		recipes_dir = self.ROOTDATA / "recipes"
		content = (
			f"Recipe: {title}\n"
			f"Categories: {json.dumps(recipe['categories'], ensure_ascii=False)}\n"
			f"Thumbnail: {image_name}\n\n"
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

			# Edits use the same file even when the title or categories change.
			if original:
				recipe_file = original["file"]
			else:
				recipe_file = recipes_dir / f"{title}.txt"
				if recipe_file.exists():
					recipe_file = recipes_dir / f"{uuid4().hex}.txt"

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

	def recipe_form(self, category=None, recipe=None, return_to=None):
		try:
			image_files = self.load_image_files()
		except OSError as error:
			messagebox.showerror("Could not load images", str(error), parent=self.root)
			return
		editing = recipe is not None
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

		image_names = [image_path.name for image_path in image_files]
		selected_image = recipe["image"].name if editing else ""
		image = tk.StringVar(value=selected_image)
		ttk.Label(form, text="Thumbnail image (required)").grid(row=2, column=0, sticky="w", pady=5)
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
		if recipe:
			ingredients.insert("1.0", recipe["ingredients"])
			steps.insert("1.0", recipe["steps"])
		form.columnconfigure(1, weight=1)
		form.rowconfigure(3, weight=1)
		form.rowconfigure(4, weight=2)

		def save():
			title = name.get().strip()
			if not title:
				messagebox.showerror("Name required", "Enter a recipe name.", parent=self.root)
				return
			image_path = self.ROOTDATA / "images" / image.get()
			if image.get() not in image_names or not image_path.is_file():
				messagebox.showerror(
					"Image required", "Select a thumbnail from the list or click Browse to add a photo.",
					parent=self.root,
				)
				return
			updated_recipe = {
				"name": title,
				"categories": [category_names[index] for index in category_list.curselection()],
				"image": image_path,
				"ingredients": ingredients.get("1.0", "end-1c").strip(),
				"steps": steps.get("1.0", "end-1c").strip(),
			}
			if self.write_recipe_file(updated_recipe, original=recipe):
				if return_to:
					return_to()
				else:
					self.show_recipes(category)

		actions = ttk.Frame(self.root, padding=(20, 0, 20, 18))
		actions.pack(fill="x")
		ttk.Button(actions, text="Save" if editing else "Add", command=save).pack(
			side="right", padx=(8, 0)
		)
		ttk.Button(actions, text="Cancel", command=back).pack(side="right")
		name.focus_set()

	def show_recipe(self, category, recipe):
		self.clear()
		self.header(recipe["name"], lambda: self.show_recipes(category))
		active_names = {item["name"].casefold() for item in self.categories}
		categories = ", ".join(name for name in recipe["categories"] if name.casefold() in active_names) or "None"
		ttk.Label(self.root, text=f"Categories: {categories}").pack(anchor="w", padx=20, pady=(0, 8))
		self.thumbnail(self.root, recipe.get("image", "🍽️"), 100).pack(fill="x", padx=20, pady=(0, 14))
		split = ttk.Panedwindow(self.root, orient="horizontal")
		split.pack(fill="both", expand=True, padx=20, pady=(0, 20))
		left = ttk.LabelFrame(split, text="Ingredients", padding=12)
		right = ttk.LabelFrame(split, text="Steps", padding=12)
		split.add(left, weight=1)
		split.add(right, weight=2)
		self.readonly_text(left, recipe.get("ingredients", ""))
		self.readonly_text(right, recipe.get("steps", ""))

	@staticmethod
	def readonly_text(parent, value):
		widget = tk.Text(parent, wrap="word", relief="flat", padx=5, pady=5)
		widget.pack(fill="both", expand=True)
		widget.insert("1.0", value or "—")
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
