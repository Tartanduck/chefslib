import csv
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image, ImageTk


class RecipeLibrary:
	COLORS = ("#e9a598", "#e8c66a", "#8ab6a0", "#9baed0", "#c49bc9")
	ROOTDATA = r"C:\Users\rober\OneDrive\Documents\school\CSUSM\CS100\cheflib\data"

	def __init__(self, root):
		self.root = root
		self.root.title("Chef's Recipe Library")
		self.root.geometry("820x600")
		self.root.minsize(650, 450)
		self.categories = self.load_categories()
		self.show_categories()

	@classmethod
	def load_categories(cls):
		categories_file = Path(cls.ROOTDATA) / "categories.txt"
		images_dir = Path(cls.ROOTDATA) / "images"
		categories = []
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
		images_dir = Path(cls.ROOTDATA) / "images"
		if not images_dir.is_dir():
			raise FileNotFoundError(f"Image folder not found: {images_dir}")
		extensions = {".bmp", ".gif", ".jpeg", ".jpg", ".png", ".webp"}
		return sorted(
			(
				image_path for image_path in images_dir.iterdir()
				if image_path.is_file() and image_path.suffix.casefold() in extensions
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
		if len(header_lines) != 3 or not header_lines[0].startswith("Recipe: ") \
				or not header_lines[1].startswith("Category: ") \
				or not header_lines[2].startswith("Thumbnail: "):
			raise ValueError(f"Invalid recipe file header: {recipe_file}")

		name = header_lines[0][len("Recipe: "):]
		category_name = header_lines[1][len("Category: "):]
		image_name = header_lines[2][len("Thumbnail: "):]
		if not name or not category_name or Path(image_name).name != image_name:
			raise ValueError(f"Invalid recipe file header: {recipe_file}")
		image_path = Path(cls.ROOTDATA) / "images" / image_name
		if not image_path.is_file():
			raise FileNotFoundError(f"Recipe thumbnail not found: {image_path}")
		return {
			"name": name,
			"category": category_name,
			"image": image_path,
			"ingredients": ingredients,
			"steps": steps.rstrip("\n"),
		}

	@classmethod
	def load_category_recipes(cls, category_name):
		recipes_dir = Path(cls.ROOTDATA) / "recipes"
		if not recipes_dir.exists():
			return []
		if not recipes_dir.is_dir():
			raise NotADirectoryError(f"Recipe folder is not a directory: {recipes_dir}")
		recipes = []
		for recipe_file in sorted(recipes_dir.glob("*.txt"), key=lambda path: path.name.casefold()):
			recipe = cls.load_recipe_file(recipe_file)
			if recipe.pop("category").casefold() == category_name.casefold():
				recipes.append(recipe)
		return recipes

	def save_categories(self):
		categories_file = Path(self.ROOTDATA) / "categories.txt"
		try:
			with categories_file.open("w", encoding="utf-8", newline="") as file:
				writer = csv.writer(file)
				for category in self.categories:
					thumbnail = category["thumbnail"]
					thumbnail_value = (
						thumbnail.name if isinstance(thumbnail, Path) else f"emoji:{thumbnail or '📚'}"
					)
					writer.writerow((category["name"], thumbnail_value))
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

	def show_categories(self):
		self.clear()
		self.header("Chef's Recipe Library")
		ttk.Label(self.root, text="Recipe categories", padding=(20, 0)).pack(anchor="w")
		body = ttk.Frame(self.root, padding=18)
		body.pack(fill="both", expand=True)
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
		footer = ttk.Frame(self.root, padding=18)
		footer.pack(fill="x")
		ttk.Button(footer, text="＋ Add category", command=self.add_category).pack(side="left")
		ttk.Button(footer, text="＋ Add recipe", command=lambda: self.recipe_form()).pack(side="right")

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

		ttk.Label(form, text="Image name (filename in data/images)").grid(
			row=1, column=0, sticky="w", pady=5
		)
		image_entry = ttk.Entry(form, width=32)
		image_entry.grid(row=1, column=1, sticky="ew", pady=5)
		if category and isinstance(category["thumbnail"], Path):
			image_entry.insert(0, category["thumbnail"].name)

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
			image_path = Path(self.ROOTDATA) / "images" / image_name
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
		self.show_categories()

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
		if messagebox.askyesno("Remove category", f"Remove {category['name']} and its recipes?", parent=self.root):
			index = self.categories.index(category)
			self.categories.pop(index)
			if not self.save_categories():
				self.categories.insert(index, category)
				return
			self.show_categories()

	def show_recipes(self, category):
		try:
			category["recipes"] = self.load_category_recipes(category["name"])
		except (OSError, ValueError) as error:
			messagebox.showerror(
				"Could not load recipes",
				f"Category recipes could not be loaded: {error}",
				parent=self.root,
			)
			return
		self.clear()
		self.header(category["name"].title(), self.show_categories)
		body = ttk.Frame(self.root, padding=18)
		body.pack(fill="both", expand=True)
		if not category["recipes"]:
			ttk.Label(body, text="No recipes in this category yet.").pack(pady=25)
		for recipe in category["recipes"]:
			row = ttk.Frame(body, padding=9, relief="groove")
			row.pack(fill="x", pady=5)
			self.thumbnail(row, recipe.get("image", "🍽️"), 50).pack(side="left", padx=(0, 12))
			ttk.Button(row, text=recipe["name"], command=lambda r=recipe: self.show_recipe(category, r)).pack(
				side="left", fill="x", expand=True)
			ttk.Button(row, text="Edit", command=lambda r=recipe: self.recipe_form(category, r)).pack(
				side="right", padx=(8, 0)
			)
		ttk.Button(self.root, text="＋ Add recipe", command=lambda: self.recipe_form(category),
				   padding=8).pack(anchor="e", padx=20, pady=16)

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

	def write_recipe_file(self, category, recipe, overwrite=False):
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
		image_path = Path(self.ROOTDATA) / "images" / image_name
		if not image_path.is_file():
			messagebox.showerror(
				"Recipe image not found",
				f"Image not found: {image_name}",
				parent=self.root,
			)
			return False

		recipe_file = Path(self.ROOTDATA) / "recipes" / f"{title}.txt"
		content = (
			f"Recipe: {title}\n"
			f"Category: {category['name']}\n"
			f"Thumbnail: {image_name}\n\n"
			f"Ingredients:\n{recipe['ingredients']}\n\n"
			f"Steps:\n{recipe['steps']}\n"
		)
		try:
			recipe_file.parent.mkdir(parents=True, exist_ok=True)
		except OSError as error:
			messagebox.showerror(
				"Could not save recipe",
				f"Recipe changes were not saved: {error}",
				parent=self.root,
			)
			return False
		try:
			mode = "w" if overwrite else "x"
			with recipe_file.open(mode, encoding="utf-8", newline="") as file:
				file.write(content)
		except FileExistsError:
			messagebox.showerror(
				"Recipe file already exists",
				f"A recipe file named {recipe_file.name} already exists.",
				parent=self.root,
			)
			return False
		except OSError as error:
			messagebox.showerror(
				"Could not save recipe",
				f"Recipe changes were not saved: {error}",
				parent=self.root,
			)
			return False
		return True

	def save_category_recipes(self, category, recipes):
		try:
			existing_recipes = self.load_category_recipes(category["name"])
		except (OSError, ValueError) as error:
			messagebox.showerror(
				"Could not load recipes",
				f"Category recipes could not be loaded: {error}",
				parent=self.root,
			)
			return False

		recipes_dir = Path(self.ROOTDATA) / "recipes"
		existing_files = {
			recipes_dir / f"{recipe['name']}.txt"
			for recipe in existing_recipes
		}
		destinations = []
		seen_names = set()
		for recipe in recipes:
			name = recipe["name"]
			if not self.is_valid_recipe_name(name):
				messagebox.showerror(
					"Invalid recipe name",
					"Use a recipe name that is valid as a filename.",
					parent=self.root,
				)
				return False
			if name.casefold() in seen_names:
				messagebox.showerror(
					"Duplicate recipe",
					"Recipe names must be unique within a category.",
					parent=self.root,
				)
				return False
			seen_names.add(name.casefold())
			destination = recipes_dir / f"{name}.txt"
			if destination.exists() and destination not in existing_files:
				messagebox.showerror(
					"Recipe file already exists",
					f"A recipe file named {destination.name} already exists.",
					parent=self.root,
				)
				return False
			destinations.append(destination)

		try:
			recipes_dir.mkdir(parents=True, exist_ok=True)
		except OSError as error:
			messagebox.showerror(
				"Could not save recipes",
				f"Category recipes were not saved: {error}",
				parent=self.root,
			)
			return False

		for recipe, destination in zip(recipes, destinations):
			if not self.write_recipe_file(category, recipe, overwrite=destination in existing_files):
				return False

		for stale_file in existing_files.difference(destinations):
			try:
				stale_file.unlink()
			except OSError as error:
				messagebox.showerror(
					"Could not save recipes",
					f"Category recipes were not fully saved: {error}",
					parent=self.root,
				)
				return False
		return True

	def recipe_form(self, category=None, recipe=None):
		try:
			image_files = self.load_image_files()
		except OSError as error:
			messagebox.showerror("Could not load images", str(error), parent=self.root)
			return
		if not image_files:
			messagebox.showerror(
				"No images found",
				"Add an image to the data/images folder before saving a recipe.",
				parent=self.root,
			)
			return

		editing = recipe is not None
		back = lambda: self.show_recipes(category) if category else self.show_categories()
		self.clear()
		self.header("Edit recipe" if editing else "Add recipe", back)
		form = ttk.Frame(self.root, padding=20)
		form.pack(fill="both", expand=True)
		ttk.Label(form, text="Recipe name").grid(row=0, column=0, sticky="w", pady=5)
		name = ttk.Entry(form)
		name.grid(row=0, column=1, sticky="ew", pady=5)
		if recipe:
			name.insert(0, recipe["name"])

		ttk.Label(form, text="Category").grid(row=1, column=0, sticky="w", pady=5)
		selected = tk.StringVar(value=category["name"] if category else (
			self.categories[0]["name"] if self.categories else ""
		))
		choices = ttk.Combobox(
			form,
			textvariable=selected,
			state="disabled" if editing else "readonly",
			values=[item["name"] for item in self.categories],
		)
		choices.grid(row=1, column=1, sticky="ew", pady=5)

		image_names = [image_path.name for image_path in image_files]
		selected_image = recipe["image"].name if recipe else image_names[0]
		image = tk.StringVar(value=selected_image)
		ttk.Label(form, text="Thumbnail image").grid(row=2, column=0, sticky="w", pady=5)
		image_choices = ttk.Combobox(
			form,
			textvariable=image,
			state="readonly",
			values=image_names,
		)
		image_choices.grid(row=2, column=1, sticky="ew", pady=5)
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
			target = category if editing else next(
				(item for item in self.categories if item["name"] == selected.get()),
				None,
			)
			if target is None:
				messagebox.showerror("Category required", "Add a category before saving a recipe.", parent=self.root)
				return
			if not title:
				messagebox.showerror("Name required", "Enter a recipe name.", parent=self.root)
				return
			image_path = Path(self.ROOTDATA) / "images" / image.get()
			if image_path not in image_files:
				messagebox.showerror("Image required", "Choose an image from the images folder.", parent=self.root)
				return
			updated_recipe = {
				"name": title,
				"image": image_path,
				"ingredients": ingredients.get("1.0", "end-1c").strip(),
				"steps": steps.get("1.0", "end-1c").strip(),
			}
			updated_recipes = list(target["recipes"])
			if editing:
				updated_recipes[updated_recipes.index(recipe)] = updated_recipe
			else:
				updated_recipes.append(updated_recipe)
			if not self.save_category_recipes(target, updated_recipes):
				return
			target["recipes"] = updated_recipes
			self.show_recipes(target)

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
	RecipeLibrary(root)
	root.mainloop()
